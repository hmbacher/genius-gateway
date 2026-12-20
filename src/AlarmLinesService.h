/**
 * @file AlarmLinesService.h
 * @brief Alarm Lines service for managing genius alarm line communication
 *
 * @copyright Copyright (c) 2024-2025 Genius Gateway Project
 * @license AGPL-3.0 with Commons Clause
 *
 * This file is part of Genius Gateway.
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU Affero General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version, with the Commons Clause restriction.
 *
 * "Commons Clause" License Condition v1.0
 * The Software is provided to you by the Licensor under the License,
 * as defined below, subject to the following condition:
 * Without limiting other conditions in the License, the grant of rights
 * under the License will not include, and the License does not grant to you,
 * the right to Sell the Software.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
 * GNU Affero General Public License for more details.
 *
 * See https://github.com/hmbacher/genius-gateway/blob/main/LICENSE for details.
 */

#pragma once

#include <ESP32SvelteKit.h>
#include <EventSocket.h>
#include <FSPersistence.h>
#include <HttpEndpoint.h>
#include <atomic>
#include <JsonUtils.h>
#include <SecurityManager.h>
#include <PsychicHttp.h>
#include <CC1101Controller.h>
#include <Utils.hpp>
#include <cc1101.h>
#include <nvs_flash.h>
#include <nvs.h>
#include <map>
#include <AlarmPublishingSettingsService.h>
#include <HomeAssistant/HAService.h>
#include <HomeAssistant/HADevice.h>
#include <HomeAssistant/HAButton.h>
#include <HomeAssistant/HASensor.h>
#include <PsychicMqttClient.h>
#include <SettingValue.h>
#include <GeniusLineCode.h>
#include <functional>


#define ALARMLINES_FILE "/config/alarm-lines.json"            ///< Configuration file path
#define ALARMLINES_SERVICE_PATH "/rest/alarm-lines"           ///< HTTP REST API service endpoint
#define ALARMLINES_PATH_ACTIONS ALARMLINES_SERVICE_PATH "/do" ///< HTTP endpoint for actions
#define ALARMLINES_ID_BROADCAST 0xFFFFFFFF                    ///< Broadcast alarm line ID (all lines)
#define ALARMLINES_ID_NONE 0x00000000                         ///< No alarm line ID (unassigned)
#define ALARMLINES_MAX_NUM 100                                ///< Maximum number of alarm lines supported

#define ALARMLINES_NAME_MAX_LENGTH 100                        ///< Maximum length for alarm line names
#define ALARMLINES_AUTO_NAME_FORMAT "Line %lu"                 ///< Name of an alarm line that was heard (%lu: line ID, decimal)
#define ALARMLINES_ORIGIN_ID "alarm-lines"                    ///< Origin ID for update handler tracking
/// Origin ID of a change made by the packet reception task (line added or line setting learned from a
/// packet): it must not publish to Home Assistant there - see syncHaSubDevices()
#define ALARMLINES_ORIGIN_ID_PACKET "alarm-lines-packet"
#define ALARMLINES_TX_TASK_STACK_SIZE 4096                    ///< Stack size for transmission task in bytes
#define ALARMLINES_TX_TASK_PRIORITY 20                        ///< Priority level for transmission task
#define ALARMLINES_TX_TASK_NAME "alarmlines-tx"               ///< Name identifier for transmission task
#define ALARMLINES_TX_TASK_CORE_AFFINITY 1                    ///< CPU core affinity for transmission task (0 or 1)
#define ALARMLINES_TX_PERIOD_TIMER_NAME "alarmlines-tx-timer" ///< Timer name for transmission period timing
#define ALARMLINES_TX_TIMEOUT_MS 10000LU                      ///< Transmission timeout in milliseconds (10 seconds)
/// A step of the transmission task that takes longer is logged as stuck: the burst is 3.1 s, its own
/// stall watchdog ends it after ALARMLINES_TX_TIMEOUT_MS without progress, every other step takes
/// milliseconds
#define ALARMLINES_TX_STEP_STUCK_MS 30000LU

/// Task notification array index for transmission task (must be < CONFIG_FREERTOS_TASK_NOTIFICATION_ARRAY_ENTRIES)
#define ALARMLINES_TX_TASK_NOTIFICATION_INDEX 0

/// Maximum ticks to wait between packet transmission iterations
#define ALARMLINES_TX_TASK_ITERATION_MAX_WAITING_TICKS pdMS_TO_TICKS(1000) // 1 second

// --- Repetition timing model (aligned with the genuine radio modules) --------
// The RM rebroadcasts a message for a fixed *window* and writes the remaining
// window time into the on-air Remaining-TX-Time field, sampled at 2048 Hz
// (32768 Hz Timer_B >> 4). It stores neither a repetition count nor a step: each
// repeat is fired by the CC1101 end-of-packet (GDO) event, so the on-air period
// is simply the frame airtime. cc1101_send_data() already blocks until
// end-of-packet, so airtime is emergent - we never compute it.

#define ALARMLINES_REMTX_TICK_HZ 2048ULL       ///< Remaining-TX-Time tick rate (Timer_B 32768 Hz >> 4)

// Broadcast windows from the RM radio_tx_window table (durations, not counts):
#define ALARMLINES_TX_WINDOW_LONG_US 3100000   ///< class 0: 0x18CCC ticks @32768 Hz = 3.100 s (alarm / line-test / ConfigCheckProbe)
#define ALARMLINES_TX_WINDOW_SHORT_US 208500   ///< class 1: 0x1AB0 ticks = 0.2085 s (CommissioningProbe)

// Constant-mode pacing: a fixed period above the longest frame airtime (~9.4 ms),
// frame-length independent. The esp_timer/notify wait enforces it and yields the
// remainder of the period each iteration.
#define ALARMLINES_TX_PERIOD_US 10000          ///< Constant-mode inter-send period (us)

// Hard safety cap on repetitions (the RM uses a ~37 s backstop):
#define ALARMLINES_TX_MAX_REPEAT 600

/// Duration of one full ConfigCheckProbe TX sweep ~ the window (used to size the response window)
#define ALARMLINES_CONFIGCHECKPROBE_SWEEP_MS (ALARMLINES_TX_WINDOW_LONG_US / 1000)

/// Inter-send pacing mode for alarm-line transmissions (see the TX loop).
enum class TxTimingMode : uint8_t
{
    ConstantPeriod = 0, ///< Fixed safe period (ALARMLINES_TX_PERIOD_US), frame-length independent (default)
    Realistic = 1,      ///< Airtime-paced like the RMs: back-to-back send + a one-tick (1 ms) safety yield
};

/// What the transmission task is doing - for the log when an order cannot be handed over or a step
/// takes too long (a gateway whose task hung after a transmission sent nothing any more)
enum class TxStep : uint8_t
{
    Waiting = 0,     ///< Waits for the next order
    IndicatorOn,     ///< Radio indicator of the web interface to "transmitting"
    RxMonitoringOff, ///< RX monitoring off
    RxFifoFlush,     ///< RX FIFO flushed, radio to IDLE
    Burst,           ///< The copies go out
    IndicatorOff,    ///< Radio indicator back to "receiving"
    FinishedEvent,   ///< Event "action finished" to the web interfaces
    FinishedMqtt,    ///< Transmission state of the line to Home Assistant
    ReceiveState,    ///< Radio back to RX
    RxMonitoringOn,  ///< RX monitoring on
    FinishedLog,     ///< Log line at the end
};

#define ALARMLINES_EVENT_NEW_LINE "new-alarm-line"                    ///< WebSocket event for new alarm line discovery
#define ALARMLINES_EVENT_ACTION_STARTED "alarm-line-action-started"   ///< WebSocket event for action start notification
#define ALARMLINES_EVENT_ACTION_FINISHED "alarm-line-action-finished" ///< WebSocket event for action completion notification
#define ALARMLINES_EVENT_ADOPTION "alarm-line-adoption"               ///< WebSocket event: an adoption waits, succeeded or ended

#define ALARMLINES_PATH_ADOPT ALARMLINES_SERVICE_PATH "/adopt"         ///< Start an adoption (POST), its state (GET)
#define ALARMLINES_PATH_ADOPT_CANCEL ALARMLINES_PATH_ADOPT "/cancel"   ///< End a waiting adoption
/// How long the gateway waits for the proof after an adoption was started
#define ALARMLINES_ADOPT_WINDOW_MS (5UL * 60UL * 1000UL)
/// After the proof the test is ended: not before the copies of its start are off the air
#define ALARMLINES_ADOPT_STOP_DELAY_MS 4000UL
/// ... and the end is tried this long while the radio is busy
#define ALARMLINES_ADOPT_STOP_RETRY_MS 15000UL
/// The transmitter task takes the stop within that time: only then its sending tells whether the stop is off the air
#define ALARMLINES_ADOPT_STOP_HANDOVER_MS 1000UL

#define ALARMLINES_NVS_NAMESPACE "gg-alarmlines" ///< NVS namespace for alarm lines data storage
#define ALARMLINES_NVS_SEQ_KEY "pkt_seq_num"     ///< NVS key for packet sequence number storage
#define ALARMLINES_NVS_SEQ_DEFAULT 0             ///< Default packet sequence number value
#define ALARMLINES_NVS_REG_INIT_KEY "reg_init"   ///< NVS key: the registered lines were taken over once (see begin())
#define ALARMLINES_NVS_REG_LINES_KEY "reg_lines" ///< NVS key: IDs of the registered alarm lines (blob of uint32_t)

/// Colours proposed for alarm lines, in this order (the first is the blue of the radio survey map).
/// The same in the light and in the dark design; they keep away from the red of a fault and the
/// amber of a weak spot.
static const uint32_t ALARMLINES_COLOR_TABLE[] = {
    0x257de0, 0x3fad1e, 0xa30877, 0x516000, 0x6a37bf, 0x04a19b, 0x9e5cad, 0x1746f4,
    0x8f791b, 0x285994, 0xb386e4, 0x348757, 0x006154, 0xcb4afc, 0xe22cc9, 0x6e9b55};
#define ALARMLINES_COLOR_COUNT (sizeof(ALARMLINES_COLOR_TABLE) / sizeof(ALARMLINES_COLOR_TABLE[0]))
#define ALARMLINES_COLOR_NONE 0xFFFFFFFFu ///< No colour given

/// Enumeration for alarm line acquisition methods
typedef enum alarm_line_acquisition
{
    ALA_MIN = -1,      ///< Boundary check minimum value
    ALA_BUILT_IN = 0,  ///< Not used any more (was the built-in broadcast line); kept for the numbering
    ALA_GENIUS_PACKET, ///< Discovered via received genius packet
    ALA_MANUAL,        ///< Manually added via web interface
    ALA_ACOUSTIC,      ///< Discovered via acoustic device readout
    ALA_SIGNAL_PROBE,  ///< Discovered via signal probe
    ALA_MAX            ///< Boundary check maximum value
} alarm_line_acquisition_t;

/// Where the line setting (rotary position) of an alarm line comes from
typedef enum alarm_line_code_source
{
    LCS_AUTOMATIC = 0, ///< From the smoke detectors of the line; A.0 when they do not tell it
    LCS_MANUAL = 1,    ///< Set by hand
    LCS_PACKET = 2,    ///< Taken from a radio packet of the line (the one that added it, or the first one)
} alarm_line_code_source_t;

/// Structure representing a genius alarm line
typedef struct genius_alarm_line
{
    uint32_t id;                          ///< Unique alarm line ID (0xFFFFFFFF = broadcast, 0x00000000 = none)
    String name;                          ///< Human-readable alarm line name
    time_t created;                       ///< Creation timestamp (Unix epoch)
    alarm_line_acquisition_t acquisition; ///< How this line was discovered/added
    uint8_t lineCode;                     ///< Line setting when lineCodeSource is not LCS_AUTOMATIC (see GeniusLineCode.h)
    alarm_line_code_source_t lineCodeSource; ///< Where the line setting comes from
    uint32_t color;                       ///< Colour of the line in the web interface (0xRRGGBB)
    bool registered;                      ///< The line is one of this gateway: it was adopted, or was there when the firmware
                                          ///< that introduced the adoption was installed. Never taken from a file or a request
                                          ///< (AlarmLines::registeredIds decides). A line that is not registered was only heard,
                                          ///< created or imported: no actions, nothing in Home Assistant.
    bool published;                       ///< Whether the current line configuration has been published via MQTT (runtime state, not persisted)
} genius_alarm_line_t;

/// Data model class for managing alarm line collections
class AlarmLines
{
public:
    static constexpr const char *TAG = "AlarmLines"; ///< Logging tag
    std::vector<genius_alarm_line_t> lines;          ///< Vector containing all managed alarm lines
    std::vector<uint32_t> deletedLineIds;            ///< Temporary storage for deleted line IDs (populated during update)
    std::vector<uint32_t> registeredIds;             ///< IDs of the registered lines - kept in NVS by the service, not in the file
    bool registeredChanged = false;                  ///< registeredIds changed in update() and is to be stored
    bool takeOverAll = false;                        ///< Reading the file of a firmware without adoption: its lines are registered

    /// The line is registered
    bool isRegistered(uint32_t id) const
    {
        return std::find(registeredIds.begin(), registeredIds.end(), id) != registeredIds.end();
    }

    /// "#rrggbb" of a colour
    static String colorToString(uint32_t color)
    {
        char text[8];
        snprintf(text, sizeof(text), "#%06lx", (unsigned long)(color & 0xFFFFFF));
        return String(text);
    }

    /// Colour of a "#rrggbb" text, ALARMLINES_COLOR_NONE if it is none
    static uint32_t colorFromString(const char *text)
    {
        if (text == nullptr || text[0] != '#' || strlen(text) != 7)
            return ALARMLINES_COLOR_NONE;
        uint32_t color = 0;
        for (int i = 1; i < 7; i++)
        {
            const char c = text[i];
            uint32_t digit;
            if (c >= '0' && c <= '9')
                digit = c - '0';
            else if (c >= 'a' && c <= 'f')
                digit = c - 'a' + 10;
            else if (c >= 'A' && c <= 'F')
                digit = c - 'A' + 10;
            else
                return ALARMLINES_COLOR_NONE;
            color = (color << 4) | digit;
        }
        return color;
    }

    /// The colour proposed for a new line: the first of the table no line has; with every colour
    /// taken, the one the fewest lines have
    static uint32_t nextColor(const std::vector<genius_alarm_line_t> &lines, const std::vector<genius_alarm_line_t> *more = nullptr)
    {
        size_t best = 0, bestUses = SIZE_MAX;
        for (size_t i = 0; i < ALARMLINES_COLOR_COUNT; i++)
        {
            size_t uses = 0;
            for (const auto &line : lines)
                uses += line.color == ALARMLINES_COLOR_TABLE[i];
            if (more != nullptr)
                for (const auto &line : *more)
                    uses += line.color == ALARMLINES_COLOR_TABLE[i];
            if (uses < bestUses)
            {
                best = i;
                bestUses = uses;
            }
        }
        return ALARMLINES_COLOR_TABLE[best];
    }

    /// Deserialize alarm lines from JSON object
    static void read(AlarmLines &alarmLines, JsonObject &root)
    {
        JsonArray jsonDevices = root["lines"].to<JsonArray>();
        for (auto &line : alarmLines.lines)
        {
            JsonObject jsonLine = jsonDevices.add<JsonObject>();
            jsonLine["id"] = line.id;
            jsonLine["name"] = line.name;
            jsonLine["created"] = Utils::time_t_to_iso8601(line.created);
            jsonLine["acquisition"] = line.acquisition;
            jsonLine["lineCodeSource"] = line.lineCodeSource;
            if (line.lineCodeSource != LCS_AUTOMATIC)
                jsonLine["lineCode"] = line.lineCode;
            jsonLine["color"] = colorToString(line.color);
            // For the reader only: update() does not take it (see genius_alarm_line_t::registered)
            jsonLine["registered"] = line.registered;
            // Note: 'published' flag is not serialized (runtime state only)
        }

        ESP_LOGV(AlarmLines::TAG, "Alarm lines configurations read.");
    }

    /// Number of characters (not bytes) of a UTF-8 string
    static size_t nameLength(const String &name)
    {
        size_t chars = 0;
        for (size_t i = 0; i < name.length(); i++)
            if (((uint8_t)name[i] & 0xC0) != 0x80)
                chars++;
        return chars;
    }

    /// The first `chars` characters of a UTF-8 string, never cut inside one
    static String cutName(const String &name, size_t chars)
    {
        size_t count = 0, i = 0;
        for (; i < name.length(); i++)
        {
            if (((uint8_t)name[i] & 0xC0) != 0x80)
            {
                if (count == chars)
                    break;
                count++;
            }
        }
        return name.substring(0, i);
    }

    /// Update alarm lines from JSON object
    static StateUpdateResult update(JsonObject &root, AlarmLines &alarmLines, const String &originId)
    {
        if (root["lines"].is<JsonArray>())
        {
            // Checked as the web interface does: each ID only once, a name of 1 to
            // ALARMLINES_NAME_MAX_LENGTH characters, a known acquisition, at most ALARMLINES_MAX_NUM lines.
            // An update over the API that fails a check changes nothing (HTTP: 400). From the settings
            // file (FSPersistence passes its path) the line is repaired or left out instead - refusing
            // the file would lose every line.
            const bool fromFile = originId.startsWith("/config/");

            // Track current line IDs before clearing
            std::vector<uint32_t> oldLineIds;
            oldLineIds.reserve(alarmLines.lines.size());
            for (const auto &line : alarmLines.lines)
            {
                oldLineIds.push_back(line.id);
            }

            // Parse new lines from JSON
            std::vector<uint32_t> newLineIds;
            std::vector<genius_alarm_line_t> newLines;

            for (JsonVariant jsonLineArrItem : root["lines"].as<JsonArray>())
            {
                JsonObject jsonLine = jsonLineArrItem.as<JsonObject>();
                if (!jsonLine["id"].is<uint32_t>() ||
                    !jsonLine["name"].is<String>() ||
                    !jsonLine["created"].is<String>() ||
                    !jsonLine["acquisition"].is<alarm_line_acquisition_t>())
                {
                    ESP_LOGE(AlarmLines::TAG, "Invalid alarm line configuration.");
                    return StateUpdateResult::ERROR;
                }

                genius_alarm_line_t newLine;
                newLine.id = jsonLine["id"].as<uint32_t>();
                if (newLine.id == ALARMLINES_ID_NONE)
                {
                    ESP_LOGW(AlarmLines::TAG, "Skipping reserved alarm line ID: None (0 / 0x00000000).");
                    continue;
                }
                if (newLine.id == ALARMLINES_ID_BROADCAST)
                {
                    ESP_LOGW(AlarmLines::TAG, "Skipping reserved alarm line ID: Broadcast (4294967295 / 0xFFFFFFFF).");
                    continue;
                }
                if (newLines.size() >= ALARMLINES_MAX_NUM)
                {
                    ESP_LOGE(AlarmLines::TAG, "Too many alarm lines. Maximum allowed is %d.", ALARMLINES_MAX_NUM);
                    if (!fromFile)
                        return StateUpdateResult::ERROR;
                    break;
                }
                if (std::find(newLineIds.begin(), newLineIds.end(), newLine.id) != newLineIds.end())
                {
                    ESP_LOGW(AlarmLines::TAG, "Alarm line %lu is listed twice.", (unsigned long)newLine.id);
                    if (!fromFile)
                        return StateUpdateResult::ERROR;
                    continue; // the first one is kept
                }

                newLine.name = jsonLine["name"].as<String>();
                const size_t length = nameLength(newLine.name);
                if (length < 1 || length > ALARMLINES_NAME_MAX_LENGTH)
                {
                    ESP_LOGW(AlarmLines::TAG, "Alarm line %lu: the name must have 1 to %d characters, it has %u.",
                             (unsigned long)newLine.id, ALARMLINES_NAME_MAX_LENGTH, (unsigned)length);
                    if (!fromFile)
                        return StateUpdateResult::ERROR;
                    if (length < 1)
                    {
                        char autoName[48];
                        snprintf(autoName, sizeof(autoName), ALARMLINES_AUTO_NAME_FORMAT, (unsigned long)newLine.id);
                        newLine.name = autoName;
                    }
                    else
                    {
                        newLine.name = cutName(newLine.name, ALARMLINES_NAME_MAX_LENGTH);
                    }
                }

                newLine.created = Utils::iso8601_to_time_t(jsonLine["created"].as<String>());
                const int acquisition = jsonLine["acquisition"].as<int>();
                if (acquisition <= ALA_MIN || acquisition >= ALA_MAX)
                {
                    ESP_LOGW(AlarmLines::TAG, "Alarm line %lu: unknown acquisition %d.", (unsigned long)newLine.id,
                             acquisition);
                    if (!fromFile)
                        return StateUpdateResult::ERROR;
                    newLine.acquisition = ALA_MANUAL;
                }
                else
                {
                    newLine.acquisition = (alarm_line_acquisition_t)acquisition;
                }

                // Line setting: optional (older files and exports have none -> automatic)
                newLine.lineCode = GENIUS_LINE_CODE_A0;
                newLine.lineCodeSource = LCS_AUTOMATIC;
                if (jsonLine["lineCodeSource"].is<int>())
                {
                    const int source = jsonLine["lineCodeSource"].as<int>();
                    const int code = jsonLine["lineCode"].is<int>() ? jsonLine["lineCode"].as<int>() : -1;
                    if ((source == LCS_MANUAL || source == LCS_PACKET) && code >= 0 && code < 0xFF &&
                        genius_line_code_valid((uint8_t)code))
                    {
                        newLine.lineCode = (uint8_t)code;
                        newLine.lineCodeSource = (alarm_line_code_source_t)source;
                    }
                    else if (source != LCS_AUTOMATIC)
                        ESP_LOGW(AlarmLines::TAG, "Alarm line %lu: invalid line setting (source %d, code %d), set to automatic.",
                                 (unsigned long)newLine.id, source, code);
                }

                // Registered or not is never read from the request or the file. Only the file of a
                // firmware that had no adoption yet is taken as it is, once (see the service's begin()).
                if (fromFile && alarmLines.takeOverAll && !alarmLines.isRegistered(newLine.id))
                {
                    alarmLines.registeredIds.push_back(newLine.id);
                    alarmLines.registeredChanged = true;
                }
                newLine.registered = alarmLines.isRegistered(newLine.id);

                // Check if this line existed before and preserve its published state if unchanged
                newLine.published = false;
                newLine.color = ALARMLINES_COLOR_NONE;
                for (const auto &oldLine : alarmLines.lines)
                {
                    if (oldLine.id == newLine.id)
                    {
                        newLine.color = oldLine.color;
                        // Line exists and name hasn't changed - preserve published state
                        if (oldLine.name == newLine.name)
                            newLine.published = oldLine.published;
                        break;
                    }
                }

                // Colour: the one given; without one the line keeps its own, a new line gets the
                // next of the table
                if (jsonLine["color"].is<const char *>())
                {
                    const uint32_t given = colorFromString(jsonLine["color"].as<const char *>());
                    if (given != ALARMLINES_COLOR_NONE)
                        newLine.color = given;
                    else if (!fromFile)
                    {
                        ESP_LOGW(AlarmLines::TAG, "Alarm line %lu: the colour must be given as #rrggbb.", (unsigned long)newLine.id);
                        return StateUpdateResult::ERROR;
                    }
                }
                if (newLine.color == ALARMLINES_COLOR_NONE)
                    newLine.color = nextColor(newLines, &alarmLines.lines);

                newLines.push_back(newLine);
                newLineIds.push_back(newLine.id);

                ESP_LOGV(AlarmLines::TAG, "Added alarm line: %s", newLine.name.c_str());
            }

            // Detect deleted lines (in old list but not in new list)
            alarmLines.deletedLineIds.clear();
            for (uint32_t oldId : oldLineIds)
            {
                if (std::find(newLineIds.begin(), newLineIds.end(), oldId) == newLineIds.end())
                {
                    // Line was deleted - store ID for unpublishing
                    alarmLines.deletedLineIds.push_back(oldId);
                    ESP_LOGI(AlarmLines::TAG, "Alarm line with ID %lu marked for deletion.", oldId);
                    // A line that is removed is not registered any more: added again, it has to be adopted
                    auto known = std::find(alarmLines.registeredIds.begin(), alarmLines.registeredIds.end(), oldId);
                    if (known != alarmLines.registeredIds.end())
                    {
                        alarmLines.registeredIds.erase(known);
                        alarmLines.registeredChanged = true;
                    }
                }
            }

            // Replace with new lines
            alarmLines.lines = std::move(newLines);
        }

        ESP_LOGV(AlarmLines::TAG, "AlarmLines configurations updated.");

        return StateUpdateResult::CHANGED;
    }

private:
};

/// Service class for managing alarm lines and RF transmission
class AlarmLinesService : public StatefulService<AlarmLines>
{
public:
    static constexpr const char *TAG = "AlarmLinesService"; ///< Logging tag

    AlarmLinesService(ESP32SvelteKit *sveltekit, PsychicMqttClient *mqttClient, CC1101Controller *cc1101Ctrl, AlarmPublishingSettingsService *alarmPublishingSettings);

    /// Initialize the alarm lines service
    void begin();

    /**
     * Whether an alarm line that Home Assistant knows and this gateway does not may be removed
     * there (HAService::enableLeftoverSweep). Not before the list is read and its lines are
     * registered, and not with an empty list: a list that was emptied cannot be told from one
     * that was lost.
     */
    bool haLeftoversMayBeCleared();

    /// Select the inter-send pacing mode for alarm-line transmissions.
    void setTxTimingMode(TxTimingMode mode) { _txTimingMode = mode; }
    /// Current inter-send pacing mode.
    TxTimingMode getTxTimingMode() const { return _txTimingMode; }

    /// Add a new alarm line to the system. It is not registered: it has to be adopted.
    esp_err_t addAlarmLine(uint32_t id, String name, alarm_line_acquisition_t acquisition = ALA_GENIUS_PACKET, bool toFront = false,
                           int packetLineCode = -1);

    /**
     * @brief A radio packet of an alarm line was received
     *
     * A line the gateway does not have yet is put on its list as a line that was heard, named
     * after its ID (ALARMLINES_AUTO_NAME_FORMAT). It is not registered: the gateway sends nothing
     * for it and Home Assistant is not told about it. Cheap for a line that is known already.
     *
     * @param id       Alarm line ID taken from the packet
     * @param lineCode Line code of the radio module that originated the packet: the new line takes it
     *                 as its line setting. -1 for a packet originated by a gateway (no line setting).
     */
    void noteLineHeard(uint32_t id, int lineCode = -1);

    /**
     * @brief Create and publish the Home Assistant sub-devices of registered lines that have none yet
     *
     * For a line that was adopted. Publishes to MQTT - not for the packet handling.
     */
    void syncHaSubDevices() { _syncAlarmLineSubDevices(); }

    // ========== Adoption ==========
    // A line becomes one of the gateway only with a proof that its user has the smoke detectors at
    // hand: after the adoption of a line was started, a line test or a network test has to be
    // started at one of its smoke detectors. The gateway hears its start (passed on or not), takes
    // the line as registered and ends the test.

    /// Tells why an adoption cannot be started now (nullptr: it can) - a discovery that is running
    using AdoptionRefusal = std::function<const char *()>;
    void setAdoptionRefusal(AdoptionRefusal refusal) { _adoptionRefusal = refusal; }

    /// Has the Home Assistant entities of an adopted line published by a task that may do so
    void setAdoptedHook(std::function<void()> hook) { _adoptedHook = hook; }

    /// An adoption waits for its proof, or the test that proved it is still to be ended
    bool isAdoptionActive() const { return _adoptPhase.load() != (uint8_t)AdoptPhase::Idle; }

    /**
     * @brief The start of a line test or network test of an alarm line was received
     *
     * Called by the packet handling for a start that a radio module originated (not a gateway).
     * Cheap: the adoption itself is done by the loop of the service.
     *
     * @param lineId   Alarm line of the packet
     * @param lineCode Line code of the module that originated it
     */
    void testStartHeard(uint32_t lineId, uint8_t lineCode);

    /// Tells the line code of an alarm line from its smoke detectors (false: they do not tell it)
    using LineCodeResolver = std::function<bool(uint32_t lineId, uint8_t &code)>;

    /// Set the source of the automatic line setting (the smoke detectors of a line)
    void setLineCodeResolver(LineCodeResolver resolver) { _lineCodeResolver = resolver; }

    /**
     * @brief Line code the gateway transmits for an alarm line (line test, fire alarm, commissioning)
     *
     * A line setting set by hand or taken from a packet; automatic: the one of the smoke detectors,
     * A.0 when they do not tell it.
     */
    uint8_t effectiveLineCode(uint32_t lineId);

    /**
     * @brief Take the line setting of an automatic alarm line from a radio packet of the line
     *
     * Only for lines whose smoke detectors do not tell it. Cheap for the reception task: it is settled
     * on a list of such lines, the state is only touched when a line takes the line code.
     *
     * @param lineId   Alarm line ID of the packet
     * @param lineCode Line code of the radio module that originated the packet (not of a gateway)
     * @return true if the line took it
     */
    bool learnLineCode(uint32_t lineId, uint8_t lineCode);

    /// Rebuild the list of automatic lines whose smoke detectors do not tell the line setting
    void refreshLineCodeCache();

    /// Who writes a change of the alarm lines to flash - see FSPersistence::setWriteModeResolver()
    void setPersistenceWriteMode(FSPersistence<AlarmLines>::WriteModeResolver resolver, uint32_t maxDelayMs)
    {
        _fsPersistence.setWriteModeResolver(resolver, maxDelayMs);
    }

    /// Snapshot of (id, name) of all configured alarm lines, taken under the state lock
    std::vector<std::pair<uint32_t, std::string>> getLineNames();

    /// Increment packet sequence number and persist it
    uint8_t incPcktSeqNum();

    /// Save packet sequence number to NVS
    esp_err_t savePcktSeqNum();

    /// Load persisted packet sequence number from NVS
    esp_err_t loadPcktSeqNum();

    /**
     * @brief Transmit a single ConfigCheckProbe request sweep (silent, wildcard, direct-range).
     *
     * Prepares a 28-byte `0x55 0x06` request (broadcast, forward-class 0 = not forwarded) and
     * fires the shared TX task for one sweep. Non-blocking: returns as soon as the sweep is
     * queued. Directly reachable radio modules answer with 0x08 responses, which the gateway RX
     * path collects (see GeniusGateway). Sweep duration ≈ ALARMLINES_CONFIGCHECKPROBE_SWEEP_MS.
     *
     * @return ESP_OK if the sweep was queued, ESP_ERR_INVALID_STATE if a TX is already running.
     */
    esp_err_t transmitConfigCheckProbe();

    /**
     * @brief Start or end the line test of an alarm line - as the action of that name does
     *
     * For the radio survey, which starts a line test, listens and ends it again.
     *
     * @param lineId   The alarm line - a registered one
     * @param start    Start (true) or end (false) the test
     * @return ESP_OK if the frame was queued, ESP_ERR_NOT_FOUND for an alarm line that is not
     *         registered, ESP_ERR_INVALID_STATE while another transmission runs,
     *         ESP_ERR_NOT_ALLOWED with the radio switched off
     */
    esp_err_t triggerLineTest(uint32_t lineId, bool start)
    {
        return _triggerAction(lineId, start ? "line-test-start" : "line-test-stop");
    }

    /// The alarm line is a registered one of the gateway
    bool isRegistered(uint32_t lineId);

    /// This start was the first one of a firmware with the adoption: the lines the gateway had were
    /// taken over as registered (see begin())
    bool takenOverNow() const { return _takenOverNow; }

    /// A frame of the gateway is on air
    bool isTransmitting() const { return _isTransmitting; }

private:
    // ========== Static Constants ==========
    static const uint8_t _packet_base_linetest[];  ///< Base packet template for line test transmissions
    static const uint8_t _packet_base_firealarm[]; ///< Base packet template for fire alarm transmissions
    static const uint8_t _packet_base_configcheckprobe[]; ///< Base packet template for ConfigCheckProbe request
    static const uint8_t _packet_base_commissioning[];    ///< Base packet template for Alarm-Line Commissioning (start)
    LineCodeResolver _lineCodeResolver;            ///< Line code of a line from its smoke detectors
    SemaphoreHandle_t _lineCodeCacheMutex;         ///< Guards _linesAwaitingCode and _knownLineIds
    std::vector<uint32_t> _linesAwaitingCode;      ///< Automatic lines whose smoke detectors do not tell the line code
    std::vector<uint32_t> _knownLineIds;           ///< IDs of all lines of the list, sorted (for noteLineHeard())

    // Adoption
    enum class AdoptPhase : uint8_t
    {
        Idle = 0, ///< No adoption
        Waiting,  ///< Waits for the start of a test of the line
        Ending,   ///< Adopted; the test is still to be ended
    };
    std::atomic<uint8_t> _adoptPhase{(uint8_t)AdoptPhase::Idle};
    std::atomic<uint32_t> _adoptLineId{0};        ///< The line that is being adopted
    std::atomic<uint32_t> _adoptSinceMs{0};       ///< millis() of the start of the phase
    std::atomic<bool> _adoptProof{false};         ///< The packet handling heard the start of a test of the line
    std::atomic<uint8_t> _adoptProofCode{0xFF};   ///< ... with this line code
    std::atomic<bool> _adoptCancel{false};        ///< The adoption is to be ended
    std::atomic<bool> _adoptStopSent{false};      ///< The stop of the proving test was handed to the transmitter task
    std::atomic<bool> _listFullLogged{false};     ///< The log told that the list is full (once, until a line fits again)
    bool _takenOverNow = false;                   ///< See takenOverNow()
    AdoptionRefusal _adoptionRefusal;             ///< See setAdoptionRefusal()
    std::function<void()> _adoptedHook;           ///< See setAdoptedHook()
    uint8_t _packet_sequence_number;               ///< Current packet sequence number (persisted in NVS)

    // ========== Member Variables ==========
    // Framework and service instances
    ESP32SvelteKit *_sveltekit;               ///< Framework instance
    PsychicHttpServer *_server;               ///< HTTP server instance
    SecurityManager *_securityManager;        ///< Security management
    FeaturesService *_featureService;         ///< Feature flags service
    EventSocket *_eventSocket;                ///< WebSocket event system
    HttpEndpoint<AlarmLines> _httpEndpoint;   ///< REST API endpoint
    FSPersistence<AlarmLines> _fsPersistence; ///< File system persistence
    CC1101Controller *_cc1101Ctrl;            ///< RF controller instance

    // Task and synchronization
    TaskHandle_t _txTaskHandle;      ///< Transmission task handle
    SemaphoreHandle_t _txSemaphore;  ///< Transmission synchronization
    esp_timer_handle_t _timerHandle; ///< High precision timer handle

    // Transmission state
    volatile bool _isTransmitting;              ///< Current transmission status
    volatile bool _txIsProbeSweep = false;      ///< The queued transmission is a Signal Probe sweep, not an alarm line action
    volatile uint32_t _transmissionTimeElapsed; ///< Elapsed transmission time
    volatile uint32_t _lastTXLoop;              ///< Last transmission loop timestamp

    // Step of the transmission task (written by it only, read by the watch and the handover)
    std::atomic<uint8_t> _txStep{(uint8_t)TxStep::Waiting}; ///< TxStep the task is in
    std::atomic<uint32_t> _txStepSince{0};                  ///< millis() when it entered the step
    std::atomic<uint32_t> _txStepCount{0};                  ///< Steps entered so far - tells one stay in a step from the next
    // Kept by _watchTxTask() only
    bool _txStuckReported = false;                    ///< The current stay was logged as stuck
    uint32_t _txStuckCount = 0;                       ///< _txStepCount of the stay logged as stuck
    uint32_t _txStuckSince = 0;                       ///< _txStepSince of the stay logged as stuck
    TxStep _txStuckStep = TxStep::Waiting;            ///< Step of the stay logged as stuck

    // Transmission configuration
    uint8_t _txBuffer[CC1101_MAX_PACKET_LEN]; ///< Transmission buffer
    size_t _txDataLength;                     ///< Current transmission data length
    uint32_t _txWindowUs;                     ///< Broadcast window: Remaining-TX-Time countdown span (us)
    TxTimingMode _txTimingMode;               ///< Inter-send pacing mode (default ConstantPeriod)

    // MQTT
    PsychicMqttClient *_mqttClient;                   ///< MQTT client instance (not owned)
    AlarmPublishingSettingsService *_alarmPublishingSettings; ///< Alarm-publishing settings service
    AlarmPublishingSettings _cachedAlarmPublishingSettings;   ///< Cached copy of alarm-publishing settings
    HAService *_haService;                            ///< HA service for sub-device management

    // Last action context
    uint32_t _lastActionLineId; ///< ID of the last triggered alarm line action
    String _lastActionType;     ///< Type of the last triggered action

    // ========== HA Sub-device tracking ==========
    /// Raw pointers into HADevice-owned entities (valid while sub-device is registered)
    struct AlarmLineHA
    {
        HADevice *device;   ///< Registered sub-device (owned by HAService)
        HASensor *txSensor; ///< Transmission state sensor (owned by device)
    };
    std::map<uint32_t, AlarmLineHA> _haDevices; ///< lineId → registered HA sub-device
    std::map<uint32_t, String> _txStates;       ///< lineId → last transmission state string

    // ========== Core Loops and Timing ==========
    /// Main monitoring loop for alarm line discovery
    void _monitorLoop();

    /// Transmission loop for RF packet sending
    void _txLoop();

    /// Static wrapper for transmission loop task
    static void _txLoopImpl(void *_this)
    {
        static_cast<AlarmLinesService *>(_this)->_txLoop();
    }

    /// The transmission task enters a step (called by that task only)
    void _enterTxStep(TxStep step);

    /// Name of a step for the log
    static const char *_txStepName(TxStep step);

    /// Loop function: logs once when the transmission task stays in a step longer than
    /// ALARMLINES_TX_STEP_STUCK_MS, and when it goes on afterwards
    void _watchTxTask();

    /// Logs why an order (`what`) could not be handed over to the transmission task
    void _logTxHandoverFailed(const char *what);

    /// Timer callback for transmission timing control
    void _onTimer();

    /// Static wrapper for timer callback
    static void _onTimerImpl(void *_this)
    {
        static_cast<AlarmLinesService *>(_this)->_onTimer();
    }

    // ========== Alarm Line Management ==========
    /// Check if alarm line with given ID already exists
    bool _alarmLineExists(uint32_t id);

    /// Remove alarm line from the system
    esp_err_t _removeAlarmLine(uint32_t id);

    // ========== Action Handling ==========
    /// Process HTTP action requests for alarm line operations
    esp_err_t _performAction(PsychicRequest *request, JsonVariant &json);

    /// Trigger an action programmatically (used by MQTT command handler) - for a registered line only
    esp_err_t _triggerAction(uint32_t lineIdHostOrder, const String &action);

    // ========== Adoption ==========
    /// Start an adoption (POST {"lineId": n})
    esp_err_t _handleAdopt(PsychicRequest *request, JsonVariant &json);
    /// End a waiting adoption
    esp_err_t _handleAdoptCancel(PsychicRequest *request);
    /// State of the adoption
    esp_err_t _handleAdoptState(PsychicRequest *request);
    /// Loop function: takes the proof, ends the test, ends an adoption whose time is up
    void _adoptionLoop();
    /// Registers the line that proved itself
    void _registerLine(uint32_t lineId, uint8_t lineCode);
    /// Tells the web interfaces about the adoption ("waiting", "adopted", "expired", "cancelled")
    void _emitAdoptionEvent(uint32_t lineId, const char *state, uint32_t secondsLeft = 0);
    /// Fill the state of the adoption into a JSON object
    void _adoptionToJson(JsonObject root);

    // ========== Registered lines ==========
    /// Read the IDs of the registered lines from NVS. false: this firmware did not store them yet.
    bool _loadRegistered();
    /// Store the IDs of the registered lines (and that they were taken over) in NVS
    esp_err_t _saveRegistered();

    // ========== Event Emission ==========
    /// Emit WebSocket event for new alarm line discovery
    void _emitNewAlarmLineEvent(uint32_t id);

    /// Emit WebSocket event for action start
    void _emitActionStartedEvent(uint32_t lineIdHostOrder, const String &action);

    /// Emit WebSocket event for action completion
    void _emitActionFinishedEvent(bool timedOut = false);

    // ========== MQTT / HA Publishing ==========

    /**
     * @brief Add a HA sub-device for a single alarm line (5 buttons + 1 sensor).
     *
     * Creates an HADevice with identity "genius-alarmline-{lineId}", registers 5
     * HAButton entities (line-test start/stop, fire-alarm start/stop, commissioning
     * start) and one HASensor for the current transmission state, then calls
     * HAService::addSubDevice(). Idempotent - no-op if the device is already
     * registered.
     *
     * @param lineId  Alarm line ID
     * @param lineName Human-readable line name (used as device name in HA)
     */
    void _addAlarmLineSubDevice(uint32_t lineId, const String &lineName);

    /**
     * @brief Remove the HA sub-device for a single alarm line.
     *
     * Calls HAService::removeSubDevice() which sends empty retained payloads so
     * HA removes the device from its registry, then erases the tracking entries.
     *
     * @param lineId  Alarm line ID
     */
    void _removeAlarmLineSubDevice(uint32_t lineId);

    /**
     * @brief Synchronize HA sub-devices with the current alarm line list.
     *
     * Processes pending deletions (from AlarmLines::deletedLineIds), then adds
     * sub-devices for any line not yet registered. Also handles line renames by
     * re-creating the sub-device.
     *
     * Called from the state update handler and once from begin().
     */
    void _syncAlarmLineSubDevices(bool forHttpRequest = false);
    std::atomic<bool> _haSubDevicesReady{false};   ///< The lines read at the start are registered as HA sub-devices
    std::atomic<bool> _removalNotAnnounced{false}; ///< A line was removed over HTTP while Home Assistant could not be told

    /**
     * @brief Publish current transmission state for an alarm line.
     *
     * Updates _txStates and calls HASensor::publishState() if the sub-device is
     * registered and HA is ready.
     *
     * @param lineId  Alarm line ID
     * @param state   State string (default "Nothing")
     * @return ESP_OK on success, ESP_ERR_INVALID_STATE if HA not ready
     */
    esp_err_t _publishAlarmLineTransmissionState(uint32_t lineId, const String &state = "Nothing");

    /// Publish completion state for the last triggered action (resets to "Nothing")
    void _publishLastActionState(bool timedOut = false);

    // ========== Settings Management ==========
    /// Update cached alarm-publishing settings from AlarmPublishingSettingsService for faster access
    void _updateAlarmPublishingSettingsCache();
};
