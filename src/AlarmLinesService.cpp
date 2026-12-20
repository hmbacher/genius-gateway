/**
 * @file AlarmLinesService.cpp
 * @brief Implementation of alarm line management and RF transmission service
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

#include <AlarmLinesService.h>
#include <cc1101.h>
#include <GeniusGateway.h>
#include <AlarmPublishingSettingsService.h>
#include <PsychicMqttClient.h>
#include <WiFi.h>
#include <IPUtils.h>

/* Line code of the packets the gateway transmits for an alarm line: the templates carry A.0
 * (GENIUS_LINE_CODE_A0); _triggerAction() puts in the line setting of the line (effectiveLineCode()),
 * because radio modules set to another rotary position neither accept nor forward a packet - see
 * "Line Addressing" in docs/reverse-engineering/protocol-analysis.md. The range test addresses every line. */

/// Base packet template for alarm line test operations
const uint8_t AlarmLinesService::_packet_base_linetest[] = {
    0x02,
    0x00, 0x00, // Remaining-TX-Time (#1-2)
    GENIUS_LINE_CODE_A0,    // Line code of the addressed line (#3)
    0xFF, 0xFF, 0xFF, 0xFF, // Addressed radio module (#4-7): all
    GENIUS_LINE_CODE_A0,    // Line code of the originator (#8)
    0xFF, 0xFF, 0xFF, 0xFE, // Radio module ID, originator of the packet (0xFFFFFFFE = Gateway)
    GENIUS_LINE_CODE_A0,    // Line code of the forwarder (#13)
    0xFF, 0xFF, 0xFF, 0xFE, // Radio module ID, repeater of the packet (0xFFFFFFFE = Gateway)
    0x00, 0x00, 0x00, 0x00, // Alarm line ID (#18-#21)
    0x0F,                   // Hops (#22)
    0x00,                   // Packet sequence number (#23)
    0x48,
    0x00,
    0x66,
    0x04,
    0x00}; // Test mode (#28): GENIUS_TEST_MODE_LINE_TEST (0x04) to start, GENIUS_TEST_MODE_STOP (0x00) to stop

/// Base packet template for fire alarm operations
const uint8_t AlarmLinesService::_packet_base_firealarm[] = {
    0x02,
    0x00, 0x00, // Remaining-TX-Time (#1-2)
    GENIUS_LINE_CODE_A0,    // Line code of the addressed line (#3)
    0xFF, 0xFF, 0xFF, 0xFF, // Addressed radio module (#4-7): all
    GENIUS_LINE_CODE_A0,    // Line code of the originator (#8)
    0xFF, 0xFF, 0xFF, 0xFE, // Radio module ID, originator of the packet (0xFFFFFFFE = Gateway)
    GENIUS_LINE_CODE_A0,    // Line code of the forwarder (#13)
    0xFF, 0xFF, 0xFF, 0xFE, // Radio module ID, repeater of the packet (0xFFFFFFFE = Gateway)
    0x00, 0x00, 0x00, 0x00, // Alarm line ID (#18-#21)
    0x0F,                   // Hops (#22)
    0x00,                   // Packet sequence number (#23)
    0x48,

    0x00,
    0x00,
    0x00,
    0x00, // Fire alarm start/active flag (#28)
    0x00,
    0x00, // Fire alarm end/inactive flag (#30)
    0x00,
    0xFF, 0xFF, 0xFF, 0xFE // SN of smoke detector sensing smoke (0xFFFFFFFE = Gateway)
};

/// Base packet template for the ConfigCheckProbe request (silent direct-range reachability probe).
/// Wire layout per the captured Linienabschlusstest request (see docs/reverse-engineering/
/// protocol-analysis.md#configcheckprobe): addressed to every line code (#3 = 0xFF), broadcast Line-ID,
/// family marker 0x55 (#26) + type 0x06 (#27). 28 bytes total.
const uint8_t AlarmLinesService::_packet_base_configcheckprobe[] = {
    0x02,
    0x00, 0x00, // Remaining-TX-Time (#1-2), set per-iteration by the TX loop
    GENIUS_LINE_CODE_ANY,   // Line code of the addressed line (#3): every line - the probe is not addressed to one
    0xFF, 0xFF, 0xFF, 0xFF, // Dest SN (#4-7): broadcast
    GENIUS_LINE_CODE_A0,    // Line code of the originator (#8)
    0xFF, 0xFF, 0xFF, 0xFE, // Radio module ID, originator (#9-12) = Gateway (0xFFFFFFFE)
    GENIUS_LINE_CODE_A0,    // Line code of the forwarder (#13)
    0xFF, 0xFF, 0xFF, 0xFE, // Radio module ID, forwarder (#14-17) = Gateway (0xFFFFFFFE)
    0xFF, 0xFF, 0xFF, 0xFF, // Line-ID (#18-21): broadcast (wildcard probe)
    0x0F,                   // Hops (#22): fresh (0 hops traversed)
    0x00,                   // Packet sequence number (#23), set at TX
    0x40,                   // Flags (#24): (type<<5)|(fwd_class<<2) - type=2 (bits 5-6), fwd_class=0
                            // (bits 2-3, direct-only).
    0x00,                   // Constant (#25)
    0x55,                   // Family marker (#26): 0x55 (ConfigCheckProbe family)
    0x06};                  // Message type (#27): 0x06 = ConfigCheckProbe request

/// Base packet template for the Alarm-Line Commissioning frame (0x03), broadcast to start
/// commissioning on a line. A genuine master radio module emits this on being mounted after a
/// long button-press; every detector already on the target Line-ID then enters a ~15 min
/// commissioning/ready mode (triple-tone + green blink every 8 s), letting the installer (re)enrol
/// detectors. Wire layout per docs/reverse-engineering/protocol-analysis.md#alarm-line-commissioning,
/// confirmed against on-air captures. 37 bytes total.
/// The TX loop writes Remaining-TX-Time (#1-2); _triggerAction writes Line-ID (#18-21), sequence
/// number (#23), New Line-ID (#28-31) and the current time (#32-34).
const uint8_t AlarmLinesService::_packet_base_commissioning[] = {
    0x02,
    0x00, 0x00, // Remaining-TX-Time (#1-2), set per-iteration by the TX loop
    GENIUS_LINE_CODE_A0,    // Line code of the addressed line (#3)
    0xFF, 0xFF, 0xFF, 0xFF, // Dest SN (#4-7): broadcast
    GENIUS_LINE_CODE_A0,    // Line code of the originator (#8)
    0xFF, 0xFF, 0xFF, 0xFE, // Radio module ID, originator (#9-12) = Gateway (0xFFFFFFFE)
    GENIUS_LINE_CODE_A0,    // Line code of the forwarder (#13)
    0xFF, 0xFF, 0xFF, 0xFE, // Radio module ID, forwarder (#14-17) = Gateway (0xFFFFFFFE)
    0x00, 0x00, 0x00, 0x00, // Line-ID (#18-21): set to the selected line
    0x0F,                   // Hops (#22): fresh (0 hops traversed)
    0x00,                   // Packet sequence number (#23), set at TX
    0x45,                   // Flags (#24). Bit-fields: (type&3)<<5 | (collective&1)<<4 | (fwd_class&3)<<2 |
                            // (low2&3). Commissioning uses fwd_class=1 (STRICT, forwarded in-scope) and
                            // low2=1 -> low nibble 0x05; type=2/collective=0 give the high nibble 0x40.
                            // 0x40 | 0x04 | 0x01 = 0x45. Matches a real on-air capture.
    0x00,                   // Constant (#25)
    0x66,                   // Family marker (#26): 0x66 (commissioning / line-test family)
    0x03,                   // Message type (#27): 0x03 = Alarm-Line Commissioning
    0x00, 0x00, 0x00, 0x00, // New Line-ID (#28-31): set to the selected line
    0x00,                   // Hour (#32), set at TX from the gateway RTC
    0x00,                   // Minute (#33), set at TX
    0x00,                   // Second (#34), set at TX
    0x00, 0x00};            // Constant (#35-36)

/**
 * @brief Constructor implementation
 * @details Initializes all member variables and sets up framework dependencies.
 * HTTP endpoints and file system persistence are configured but not started.
 * RF transmission components are initialized to safe defaults.
 *
 * @note The begin() method must be called after construction to start services.
 */
AlarmLinesService::AlarmLinesService(ESP32SvelteKit *sveltekit, PsychicMqttClient *mqttClient, CC1101Controller *cc1101Ctrl, AlarmPublishingSettingsService *alarmPublishingSettings) : _sveltekit(sveltekit),
                                                                                                                                                 _server(sveltekit->getServer()),
                                                                                                                                                 _securityManager(sveltekit->getSecurityManager()),
                                                                                                                                                 _featureService(sveltekit->getFeatureService()),
                                                                                                                                                 _eventSocket(sveltekit->getSocket()),
                                                                                                                                                 _httpEndpoint(AlarmLines::read,
                                                                                                                                                               AlarmLines::update,
                                                                                                                                                               this,
                                                                                                                                                               sveltekit->getServer(),
                                                                                                                                                               ALARMLINES_SERVICE_PATH,
                                                                                                                                                               sveltekit->getSecurityManager(),
                                                                                                                                                               AuthenticationPredicates::IS_ADMIN,
                                                                                                                                                               // The names of the alarm lines title the groups of smoke detectors for every signed-in
                                                                                                                                                               // user; only reading is opened up
                                                                                                                                                               AuthenticationPredicates::IS_AUTHENTICATED),
                                                                                                                                                 _fsPersistence(AlarmLines::read,
                                                                                                                                                                AlarmLines::update,
                                                                                                                                                                this,
                                                                                                                                                                sveltekit->getFS(),
                                                                                                                                                                ALARMLINES_FILE),
                                                                                                                                                 _cc1101Ctrl(cc1101Ctrl),
                                                                                                                                                 _txTaskHandle(nullptr),
                                                                                                                                                 _txSemaphore(nullptr),
                                                                                                                                                 _timerHandle(nullptr),
                                                                                                                                                 _isTransmitting(false),
                                                                                                                                                 _transmissionTimeElapsed(0),
                                                                                                                                                 _lastTXLoop(0),
                                                                                                                                                 _txWindowUs(0),
                                                                                                                                                 _mqttClient(mqttClient),
                                                                                                                                                 _alarmPublishingSettings(alarmPublishingSettings),
                                                                                                                                                 _haService(sveltekit->getHAService()),
                                                                                                                                                 _lastActionLineId(0),
                                                                                                                                                 _lastActionType(String()),
                                                                                                                                                 _txDataLength(0),
                                                                                                                                                 _txTimingMode(TxTimingMode::ConstantPeriod),
                                                                                                                                                 _packet_sequence_number(ALARMLINES_NVS_SEQ_DEFAULT)
{
}

// ============================================================================
// Public Methods - Lifecycle
// ============================================================================

void AlarmLinesService::begin()
{
    _httpEndpoint.begin();
    // The answer to a POST is the list of lines. If the request removed lines while Home Assistant
    // could not be told, the answer carries "haInformed": false next to the list.
    _httpEndpoint.onPostResponse([this](JsonObject &root)
                                 {
                                     if (_removalNotAnnounced.exchange(false))
                                         root["haInformed"] = false;
                                 });
    _lineCodeCacheMutex = xSemaphoreCreateMutex();

    // Which lines are registered is kept in NVS, not in the file: a file can be edited and put
    // back. Without the entry this firmware runs for the first time on this gateway - the lines
    // its file holds are taken over as registered, once. Every line that comes later (heard,
    // created, imported) has to be adopted.
    const bool registeredStored = _loadRegistered();
    _takenOverNow = !registeredStored;
    _state.takeOverAll = !registeredStored;
    _fsPersistence.readFromFS();
    _state.takeOverAll = false;
    // A registered ID without a line: the list was given up (factory reset) or lost. Its lines
    // have to be adopted again.
    const size_t registeredBefore = _state.registeredIds.size();
    _state.registeredIds.erase(std::remove_if(_state.registeredIds.begin(), _state.registeredIds.end(),
                                              [this](uint32_t id)
                                              {
                                                  for (const auto &line : _state.lines)
                                                      if (line.id == id)
                                                          return false;
                                                  return true;
                                              }),
                               _state.registeredIds.end());
    if (!registeredStored || _state.registeredIds.size() != registeredBefore)
    {
        if (_saveRegistered() == ESP_OK && !registeredStored)
            ESP_LOGI(TAG, "%u alarm lines taken over as registered.", (unsigned)_state.registeredIds.size());
    }
    _state.registeredChanged = false;

    // Load the persisted packet sequence number from NVS
    if (loadPcktSeqNum() != ESP_OK)
    {
        ESP_LOGE(TAG, "Failed to load packet sequence number from NVS. Using default value: %u.", ALARMLINES_NVS_SEQ_DEFAULT);
        _packet_sequence_number = ALARMLINES_NVS_SEQ_DEFAULT;
    }

    // Initialize the semaphore for TX task synchronization
    _txSemaphore = xSemaphoreCreateBinary();
    if (_txSemaphore == nullptr)
    {
        ESP_LOGE(TAG, "Failed to create TX semaphore.");
        return;
    }

    ESP_LOGI(TAG, "TX semaphore created (%p).", _txSemaphore);

    // Create TX task for handling RF transmission operations
    BaseType_t xReturned;
    xReturned = xTaskCreatePinnedToCore(
        _txLoopImpl,
        ALARMLINES_TX_TASK_NAME,
        ALARMLINES_TX_TASK_STACK_SIZE,
        this,
        ALARMLINES_TX_TASK_PRIORITY,
        &_txTaskHandle,
        ALARMLINES_TX_TASK_CORE_AFFINITY);

    if (xReturned != pdPASS)
    {
        ESP_LOGE(TAG, "TX task creation failed.");
        return;
    }

    ESP_LOGI(TAG, "TX task created (%p).", _txTaskHandle);
    _sveltekit->addLoopFunction([this]() { _watchTxTask(); });
    _sveltekit->addLoopFunction([this]() { _adoptionLoop(); });

    // Configure ESP timer for accurate transmission intervals
    const esp_timer_create_args_t timer_args = {
        .callback = _onTimerImpl,
        .arg = this,
        .dispatch_method = ESP_TIMER_TASK,
        .name = ALARMLINES_TX_PERIOD_TIMER_NAME};

    esp_err_t ret = esp_timer_create(&timer_args, &_timerHandle);
    if (ret != ESP_OK)
        ESP_LOGE(TAG, "Failed to create TX timer.");

    // Register REST endpoint for triggering alarm line actions
    _server->on(ALARMLINES_PATH_ACTIONS,
                HTTP_POST,
                _securityManager->wrapCallback(std::bind(&AlarmLinesService::_performAction, this, std::placeholders::_1, std::placeholders::_2),
                                               AuthenticationPredicates::IS_ADMIN));

    // Adoption of an alarm line
    _server->on(ALARMLINES_PATH_ADOPT,
                HTTP_POST,
                _securityManager->wrapCallback(std::bind(&AlarmLinesService::_handleAdopt, this, std::placeholders::_1, std::placeholders::_2),
                                               AuthenticationPredicates::IS_ADMIN));
    _server->on(ALARMLINES_PATH_ADOPT,
                HTTP_GET,
                _securityManager->wrapRequest(std::bind(&AlarmLinesService::_handleAdoptState, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_ADMIN));
    _server->on(ALARMLINES_PATH_ADOPT_CANCEL,
                HTTP_POST,
                _securityManager->wrapRequest(std::bind(&AlarmLinesService::_handleAdoptCancel, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_ADMIN));

    // Register WebSocket events for real-time notifications
    _eventSocket->registerEvent(ALARMLINES_EVENT_ADOPTION);
    _eventSocket->registerEvent(ALARMLINES_EVENT_NEW_LINE);
    _eventSocket->registerEvent(ALARMLINES_EVENT_ACTION_STARTED);
    _eventSocket->registerEvent(ALARMLINES_EVENT_ACTION_FINISHED);

    // Initialize cached alarm-publishing settings
    _updateAlarmPublishingSettingsCache();

    /* Sync sub-devices and republish MQTT when alarm lines change - not for a change from the
     * packet reception task: publishing there overflows its stack, and the HA registry lock
     * would hold up reception. Its caller has syncHaSubDevices() run elsewhere. */
    this->addUpdateHandler([this](const String &originId)
                          {
                              // A registered line was removed: it is not registered any more
                              beginTransaction();
                              const bool registeredChanged = _state.registeredChanged;
                              _state.registeredChanged = false;
                              endTransaction();
                              if (registeredChanged)
                                  _saveRegistered();

                              if (originId != ALARMLINES_ORIGIN_ID_PACKET)
                                  _syncAlarmLineSubDevices(originId == HTTP_ENDPOINT_ORIGIN_ID);
                              refreshLineCodeCache();
                          },
                          false);

    /* Update cache when alarm-publishing settings change */
    if (_alarmPublishingSettings != nullptr)
    {
        _alarmPublishingSettings->addUpdateHandler([this](const String &originId)
                                                   {
                                                       this->_updateAlarmPublishingSettingsCache();
                                                   },
                                                   false);
    }

    // Register sub-devices for all lines already loaded from FS
    _syncAlarmLineSubDevices();
    _haSubDevicesReady = true;
}

bool AlarmLinesService::haLeftoversMayBeCleared()
{
    if (!_haSubDevicesReady.load())
        return false;

    // Lines that were only heard have nothing in Home Assistant: they do not tell that the list
    // was not lost
    bool any = false;
    beginTransaction();
    for (const auto &line : _state.lines)
        any = any || line.registered;
    endTransaction();
    return any;
}

// ============================================================================
// Private Methods - Core Loops and Timing
// ============================================================================

void AlarmLinesService::_onTimer()
{
    // Signal TX task to proceed with next packet transmission
    xTaskNotifyGiveIndexed(_txTaskHandle, ALARMLINES_TX_TASK_NOTIFICATION_INDEX);
}

// Remaining-TX-Time field = remaining window time in 2048 Hz ticks (matches the RM:
// 32768 Hz Timer_B >> 4). Clamped to the window, so it fits a uint16 (<= 6348).
static inline uint16_t remTxFromRemainingUs(uint32_t remainingUs)
{
    return (uint16_t)(((uint64_t)remainingUs * ALARMLINES_REMTX_TICK_HZ) / 1000000ULL);
}

void AlarmLinesService::_enterTxStep(TxStep step)
{
    // The time first: whoever sees the new step sees its time
    _txStepSince = millis();
    _txStep = (uint8_t)step;
    _txStepCount++;
}

const char *AlarmLinesService::_txStepName(TxStep step)
{
    switch (step)
    {
    case TxStep::Waiting:
        return "waiting for an order";
    case TxStep::IndicatorOn:
        return "radio indicator to transmitting";
    case TxStep::RxMonitoringOff:
        return "RX monitoring off";
    case TxStep::RxFifoFlush:
        return "RX FIFO flush";
    case TxStep::Burst:
        return "burst";
    case TxStep::IndicatorOff:
        return "radio indicator to receiving";
    case TxStep::FinishedEvent:
        return "event action finished";
    case TxStep::FinishedMqtt:
        return "MQTT transmission state";
    case TxStep::ReceiveState:
        return "radio back to RX";
    case TxStep::RxMonitoringOn:
        return "RX monitoring on";
    case TxStep::FinishedLog:
        return "log line at the end";
    }
    return "unknown";
}

void AlarmLinesService::_watchTxTask()
{
    // The count first: a step entered after it was read has a later time, never an earlier one
    const uint32_t count = _txStepCount;
    const TxStep step = (TxStep)_txStep.load();
    const uint32_t since = _txStepSince;

    if (_txStuckReported && count != _txStuckCount)
    {
        ESP_LOGW(TAG, "Transmitter task went on after %lu s in step '%s'.", (unsigned long)((since - _txStuckSince) / 1000),
                 _txStepName(_txStuckStep));
        _txStuckReported = false;
    }

    if (!_txStuckReported && step != TxStep::Waiting && millis() - since >= ALARMLINES_TX_STEP_STUCK_MS)
    {
        ESP_LOGE(TAG, "Transmitter task stuck in step '%s' for %lu s: nothing can be sent until it goes on.",
                 _txStepName(step), (unsigned long)((millis() - since) / 1000));
        _txStuckReported = true;
        _txStuckCount = count;
        _txStuckSince = since;
        _txStuckStep = step;
    }
}

void AlarmLinesService::_logTxHandoverFailed(const char *what)
{
    const TxStep step = (TxStep)_txStep.load();
    const unsigned long forMs = millis() - _txStepSince;
    if (step == TxStep::Waiting)
        ESP_LOGE(TAG, "%s not handed over to the transmitter task: an order handed over before is not taken yet (task waiting for %lu ms).",
                 what, forMs);
    else
        ESP_LOGE(TAG, "%s not handed over to the transmitter task: it is in step '%s' for %lu ms.", what, _txStepName(step), forMs);
}

void AlarmLinesService::_txLoop()
{
    ESP_LOGI(pcTaskGetName(0), "Started.");

    while (1)
    {
        // Wait for transmission request via semaphore
        _enterTxStep(TxStep::Waiting);
        if (xSemaphoreTake(_txSemaphore, portMAX_DELAY) == pdTRUE)
        {
            _isTransmitting = true;
            const bool probeSweep = _txIsProbeSweep;
            _enterTxStep(TxStep::IndicatorOn);
            _cc1101Ctrl->setTransmitting(true); // surface TX state to the Web UI radio indicator

            // Temporarily disable RX monitoring to avoid interference
            _enterTxStep(TxStep::RxMonitoringOff);
            _cc1101Ctrl->disableRXMonitoring();

            // Drop the radio to IDLE before the first packet. The sweep starts from RX, and strobing
            // STX straight from RX is gated by the CC1101's Clear-Channel-Assessment (MCSM1.CCA_MODE
            // = "transmit unless currently receiving"): on a busy 868 MHz band the channel is rarely
            // clear, so the first STX is rejected, GDO0 never asserts, and iteration 1 fails with
            // "GDO0 timeout: line did not go high". From IDLE, STX is an unconditional IDLE->TX;
            // packets 2..N transition FSTXON->TX and were never affected. SFRX also clears any
            // RX-FIFO overflow accumulated while listening on the busy channel.
            _enterTxStep(TxStep::RxFifoFlush);
            cc1101_flush_rx_fifo();

            // Initialize transmission monitoring
            _enterTxStep(TxStep::Burst);
            bool timedOut = false;
            _transmissionTimeElapsed = 0;
            _lastTXLoop = millis();

            const uint16_t remTxStart = remTxFromRemainingUs(_txWindowUs);
            ESP_LOGI(pcTaskGetName(0), "Starting transmission: mode=%s, window=%.3f s, Remaining-TX-Time start=%u (0x%04x).",
                     _txTimingMode == TxTimingMode::Realistic ? "realistic" : "constant",
                     _txWindowUs / 1e6, remTxStart, remTxStart);

            // Anchor the countdown: the on-air Remaining-TX-Time field is (window - elapsed),
            // exactly like the RM's `remaining = window - (now - t0)`. The burst ends when the
            // window elapses (normal termination), or via the safety cap / stall watchdog.
            const int64_t t0Us = esp_timer_get_time();
            int i = 0;

            // Drain any stale notification so the first constant-mode wait blocks correctly.
            ulTaskNotifyTakeIndexed(ALARMLINES_TX_TASK_NOTIFICATION_INDEX, pdTRUE, 0);

            for (;;)
            {
                int64_t remainingUs = (int64_t)_txWindowUs - (esp_timer_get_time() - t0Us);
                if (remainingUs <= 0 || i >= ALARMLINES_TX_MAX_REPEAT)
                    break; // window elapsed (normal termination) or safety cap

                // Per-iteration stall watchdog
                if ((millis() - _lastTXLoop) >= ALARMLINES_TX_TIMEOUT_MS)
                {
                    ESP_LOGW(TAG, "Transmission timeout reached (%lu ms). Cancelling running transmission.", ALARMLINES_TX_TIMEOUT_MS);
                    timedOut = true;
                    break;
                }

                // Constant mode: arm the fixed period *before* the send so the airtime counts
                // toward it; the wait below then yields the remainder (period - airtime).
                if (_txTimingMode == TxTimingMode::ConstantPeriod)
                {
                    if (esp_timer_start_once(_timerHandle, ALARMLINES_TX_PERIOD_US) != ESP_OK)
                    {
                        ESP_LOGE(TAG, "Failed to start TX timer.");
                        break;
                    }
                }

                // Write Remaining-TX-Time = remaining window time (2048 Hz), then transmit.
                *(uint16_t *)&_txBuffer[1] = remTxFromRemainingUs((uint32_t)remainingUs);
                esp_err_t sent = cc1101_send_data(_txBuffer, _txDataLength); // blocks until end-of-packet (airtime)
                if (sent == ESP_ERR_INVALID_STATE)
                {
                    // Radio switched off or taken down while the burst ran: nothing more can go out
                    ESP_LOGW(pcTaskGetName(0), "Radio not available @ iteration %d. Transmission cancelled.", i + 1);
                    if (_txTimingMode == TxTimingMode::ConstantPeriod)
                        esp_timer_stop(_timerHandle);
                    break;
                }
                if (sent != ESP_OK)
                    ESP_LOGE(pcTaskGetName(0), "Failed to send packet @ iteration %d.", i + 1);

                _lastTXLoop = millis();
                i++;

                // Pace + yield. Constant mode waits out the fixed period (yielding period - airtime).
                // Realistic mode runs back-to-back at airtime, with a one-tick (~1 ms) yield so the
                // busy-polling send loop still lets the idle task run (feeds the task watchdog).
                if (_txTimingMode == TxTimingMode::ConstantPeriod)
                {
                    if (ulTaskNotifyTakeIndexed(ALARMLINES_TX_TASK_NOTIFICATION_INDEX, pdTRUE, ALARMLINES_TX_TASK_ITERATION_MAX_WAITING_TICKS) != 1)
                    {
                        ESP_LOGE(TAG, "Failed to receive timer notification @ iteration %d.", i);
                        esp_timer_stop(_timerHandle);
                        break;
                    }
                }
                else // TxTimingMode::Realistic
                {
                    vTaskDelay(1); // one scheduler tick (~1 ms @1000 Hz): minimal safe yield
                }
            }

            _isTransmitting = false;
            _enterTxStep(TxStep::IndicatorOff);
            _cc1101Ctrl->setTransmitting(false); // back to listening - update the radio indicator

            // Notify clients of transmission completion. A Signal Probe sweep is no alarm line
            // action: nothing was announced as started, and the MQTT state of the last action
            // must not be published again.
            if (!probeSweep)
            {
                _enterTxStep(TxStep::FinishedEvent);
                _emitActionFinishedEvent(timedOut);
            }

            // Restore RF controller to receive state
            _enterTxStep(TxStep::ReceiveState);
            cc1101_set_rx_state();

            // Re-enable RX monitoring after transmission completion
            _enterTxStep(TxStep::RxMonitoringOn);
            _cc1101Ctrl->enableRXMonitoring();

            _enterTxStep(TxStep::FinishedLog);
            ESP_LOGI(pcTaskGetName(0), "Transmission finished.");
        }
        else
        {
            // Handle semaphore timeout (should not occur with portMAX_DELAY)
            vTaskDelay(1);
        }
    }

    // Task cleanup (should never reach here)
    vTaskDelete(NULL);
}

// ============================================================================
// Private Methods - Action Handling
// ============================================================================

esp_err_t AlarmLinesService::_performAction(PsychicRequest *request, JsonVariant &json)
{
    if (!json.is<JsonObject>())
        return request->reply(400, "application/json", "{\"success\": false, \"reason\": \"Invalid JSON\"}");

    JsonObject jsonObject = json.as<JsonObject>();
    if (!jsonObject["lineId"].is<uint32_t>())
        return request->reply(400, "application/json", "{\"success\": false, \"reason\": \"Invalid line ID.\"}");

    if (!jsonObject["action"].is<String>())
        return request->reply(400, "application/json", "{\"success\": false, \"reason\": \"Action missing or of wrong type.\"}");

    uint32_t lineIdHost = jsonObject["lineId"].as<uint32_t>();
    String action = jsonObject["action"].as<String>();

    // Delegate to programmatic trigger which sets MQTT state and starts transmission
    esp_err_t ret = _triggerAction(lineIdHost, action);
    if (ret != ESP_OK)
    {
        if (ret == ESP_ERR_INVALID_STATE)
            return request->reply(503, "application/json", "{\"success\": false, \"reason\": \"Previous action is still performed.\"}");
        if (ret == ESP_ERR_NOT_ALLOWED)
            return request->reply(409, "application/json", "{\"success\": false, \"reason\": \"Radio is switched off.\"}");
        if (ret == ESP_ERR_NOT_FOUND)
            return request->reply(404, "application/json", "{\"success\": false, \"reason\": \"Alarm line is not registered.\"}");
        return request->reply(500, "application/json", "{\"success\": false, \"reason\": \"Failed to trigger action.\"}");
    }

    return request->reply(200, "application/json", "{\"success\": true}");
}

// ============================================================================
// Private Methods - Alarm Line Management
// ============================================================================

bool AlarmLinesService::_alarmLineExists(uint32_t id)
{
    bool found = false;

    beginTransaction();
    for (const auto &line : _state.lines)
    {
        if (line.id == id)
        {
            found = true;
            break;
        }
    }
    endTransaction();

    return found;
}

// ============================================================================
// Public Methods - Alarm Line Management
// ============================================================================

esp_err_t AlarmLinesService::addAlarmLine(uint32_t id, String name, alarm_line_acquisition_t acquisition, bool toFront,
                                         int packetLineCode)
{
    if (id == ALARMLINES_ID_NONE)
    {
        ESP_LOGE(TAG, "Cannot add a line with ID %lu. This ID is reserved.", id);
        return ESP_ERR_INVALID_ARG;
    }

    if (name.length() > ALARMLINES_NAME_MAX_LENGTH)
    {
        ESP_LOGE(TAG, "Alarm line name is too long. Maximum length is %d.", ALARMLINES_NAME_MAX_LENGTH);
        return ESP_ERR_INVALID_ARG;
    }

    if (acquisition <= ALA_MIN || acquisition >= ALA_MAX)
    {
        ESP_LOGE(TAG, "Invalid acquisition type provided: %d.", acquisition);
        return ESP_ERR_INVALID_ARG;
    }

    if (id == ALARMLINES_ID_BROADCAST)
    {
        ESP_LOGE(TAG, "Cannot add a line with ID %lu. This ID is reserved.", id);
        return ESP_ERR_INVALID_ARG;
    }

    if (_alarmLineExists(id))
    {
        ESP_LOGV(TAG, "Alarm line with ID %lu already exists.", id);
        return ESP_ERR_INVALID_STATE;
    }

    genius_alarm_line_t newLine;
    newLine.id = id;
    newLine.name = name;
    newLine.created = time(nullptr);
    newLine.acquisition = acquisition;
    newLine.published = false;
    newLine.registered = false; // see genius_alarm_line_t::registered
    newLine.color = ALARMLINES_COLOR_NONE;
    newLine.lineCode = GENIUS_LINE_CODE_A0;
    newLine.lineCodeSource = LCS_AUTOMATIC;
    if (packetLineCode >= 0 && packetLineCode < 0xFF && genius_line_code_valid((uint8_t)packetLineCode))
    {
        newLine.lineCode = (uint8_t)packetLineCode;
        newLine.lineCodeSource = LCS_PACKET;
    }

    bool full = false;
    beginTransaction();
    if (_state.lines.size() >= ALARMLINES_MAX_NUM)
        full = true;
    else
    {
        newLine.color = AlarmLines::nextColor(_state.lines);
        if (toFront)
            _state.lines.insert(_state.lines.begin(), newLine);
        else
            _state.lines.push_back(newLine);
    }
    endTransaction();
    if (full)
    {
        if (!_listFullLogged.exchange(true))
            ESP_LOGW(TAG, "Alarm line %lu not added: the list holds %d alarm lines already.", id, ALARMLINES_MAX_NUM);
        return ESP_ERR_NO_MEM;
    }
    _listFullLogged = false;

    ESP_LOGI(TAG, "Added alarm line '%s' with id %lu", newLine.name.c_str(), newLine.id);

    // A line from a packet is added by the packet handling (see noteLineHeard())
    callUpdateHandlers(acquisition == ALA_GENIUS_PACKET ? ALARMLINES_ORIGIN_ID_PACKET : ALARMLINES_ORIGIN_ID);

    if (acquisition == ALA_GENIUS_PACKET) // Alarm line has been added from a genius packet
        _emitNewAlarmLineEvent(id);

    return ESP_OK;
}

void AlarmLinesService::noteLineHeard(uint32_t id, int lineCode)
{
    if (id == ALARMLINES_ID_NONE || id == ALARMLINES_ID_BROADCAST)
        return;

    xSemaphoreTake(_lineCodeCacheMutex, portMAX_DELAY);
    const bool known = std::binary_search(_knownLineIds.begin(), _knownLineIds.end(), id);
    xSemaphoreGive(_lineCodeCacheMutex);
    if (known)
        return;

    char name[40];
    snprintf(name, sizeof(name), ALARMLINES_AUTO_NAME_FORMAT, (unsigned long)id);
    addAlarmLine(id, String(name), ALA_GENIUS_PACKET, false, lineCode);
}

uint8_t AlarmLinesService::effectiveLineCode(uint32_t lineId)
{
    alarm_line_code_source_t source = LCS_AUTOMATIC;
    uint8_t code = GENIUS_LINE_CODE_A0;
    beginTransaction();
    for (const auto &line : _state.lines)
    {
        if (line.id == lineId)
        {
            source = line.lineCodeSource;
            code = line.lineCode;
            break;
        }
    }
    endTransaction();

    if (source != LCS_AUTOMATIC)
        return code;
    uint8_t fromDetectors;
    if (_lineCodeResolver && _lineCodeResolver(lineId, fromDetectors))
        return fromDetectors;
    return GENIUS_LINE_CODE_A0; // not known: as an FM Basis X
}

void AlarmLinesService::refreshLineCodeCache()
{
    std::vector<uint32_t> automatic;
    std::vector<uint32_t> all;
    beginTransaction();
    all.reserve(_state.lines.size());
    for (const auto &line : _state.lines)
    {
        all.push_back(line.id);
        if (line.lineCodeSource == LCS_AUTOMATIC && line.id != ALARMLINES_ID_NONE && line.id != ALARMLINES_ID_BROADCAST)
            automatic.push_back(line.id);
    }
    endTransaction();

    // Outside the state lock: the resolver takes the lock of the devices
    std::vector<uint32_t> awaiting;
    for (uint32_t id : automatic)
    {
        uint8_t code;
        if (!_lineCodeResolver || !_lineCodeResolver(id, code))
            awaiting.push_back(id);
    }

    std::sort(all.begin(), all.end());

    xSemaphoreTake(_lineCodeCacheMutex, portMAX_DELAY);
    _linesAwaitingCode.swap(awaiting);
    _knownLineIds.swap(all);
    xSemaphoreGive(_lineCodeCacheMutex);
}

bool AlarmLinesService::learnLineCode(uint32_t lineId, uint8_t lineCode)
{
    if (!genius_line_code_valid(lineCode))
        return false;

    bool awaiting = false;
    xSemaphoreTake(_lineCodeCacheMutex, portMAX_DELAY);
    awaiting = std::find(_linesAwaitingCode.begin(), _linesAwaitingCode.end(), lineId) != _linesAwaitingCode.end();
    xSemaphoreGive(_lineCodeCacheMutex);
    if (!awaiting)
        return false;

    bool changed = false;
    beginTransaction();
    for (auto &line : _state.lines)
    {
        if (line.id == lineId && line.lineCodeSource == LCS_AUTOMATIC)
        {
            line.lineCode = lineCode;
            line.lineCodeSource = LCS_PACKET;
            changed = true;
        }
    }
    endTransaction();
    if (!changed)
        return false;

    ESP_LOGI(TAG, "Line setting of alarm line %lu taken from a radio packet: %c.%u.", (unsigned long)lineId,
             genius_line_code_letter(lineCode), genius_line_code_number(lineCode));
    // Persist, refresh the list. Called by the packet reception task; the line setting is
    // not part of the Home Assistant entities, so nothing is to be published.
    callUpdateHandlers(ALARMLINES_ORIGIN_ID_PACKET);
    return true;
}

std::vector<std::pair<uint32_t, std::string>> AlarmLinesService::getLineNames()
{
    std::vector<std::pair<uint32_t, std::string>> names;

    beginTransaction();
    names.reserve(_state.lines.size());
    for (const auto &line : _state.lines)
        if (line.registered) // a line that was only heard is not published anywhere
            names.emplace_back(line.id, std::string(line.name.c_str()));
    endTransaction();

    return names;
}

// ============================================================================
// Private Methods - Event Emission
// ============================================================================

void AlarmLinesService::_emitNewAlarmLineEvent(uint32_t id)
{
    JsonDocument jsonDoc;
    JsonObject jsonRoot = jsonDoc.to<JsonObject>();
    jsonRoot["newAlarmLineId"] = id;
    _eventSocket->emitEvent(ALARMLINES_EVENT_NEW_LINE, jsonRoot);
}

void AlarmLinesService::_emitActionStartedEvent(uint32_t lineIdHostOrder, const String &action)
{
    JsonDocument jsonDoc;
    JsonObject jsonRoot = jsonDoc.to<JsonObject>();
    jsonRoot["lineId"] = lineIdHostOrder;
    jsonRoot["action"] = action;
    _eventSocket->emitEvent(ALARMLINES_EVENT_ACTION_STARTED, jsonRoot);
}

void AlarmLinesService::_emitActionFinishedEvent(bool timedOut)
{
    JsonDocument jsonDoc;
    JsonObject jsonRoot = jsonDoc.to<JsonObject>();
    jsonRoot["timedOut"] = timedOut;
    _eventSocket->emitEvent(ALARMLINES_EVENT_ACTION_FINISHED, jsonRoot);

    // Publish MQTT state for the last action (called by the transmission task only)
    _enterTxStep(TxStep::FinishedMqtt);
    _publishLastActionState(timedOut);
}

// ============================================================================
// Private Methods - Action Triggering
// ============================================================================

bool AlarmLinesService::isRegistered(uint32_t lineId)
{
    bool found = false;
    beginTransaction();
    for (const auto &line : _state.lines)
        found = found || (line.id == lineId && line.registered);
    endTransaction();
    return found;
}

esp_err_t AlarmLinesService::_triggerAction(uint32_t lineIdHostOrder, const String &action)
{
    if (_cc1101Ctrl != nullptr && _cc1101Ctrl->isRadioOff())
    {
        ESP_LOGW(TAG, "Radio is switched off: action '%s' not sent.", action.c_str());
        return ESP_ERR_NOT_ALLOWED;
    }

    if (_isTransmitting)
    {
        ESP_LOGW(TAG, "Previous action is still performed (step '%s' for %lu ms). Wait until it finishes to start another action.",
                 _txStepName((TxStep)_txStep.load()), (unsigned long)(millis() - _txStepSince));
        return ESP_ERR_INVALID_STATE;
    }

    // Find the alarm line name for logging
    String lineName;
    bool registered = false;
    beginTransaction();
    for (const auto &line : _state.lines)
    {
        if (line.id == lineIdHostOrder)
        {
            lineName = line.name;
            registered = line.registered;
            break;
        }
    }
    endTransaction();

    ESP_LOGI(TAG, "Action triggered: '%s' for Alarm Line ID=%lu", action.c_str(), lineIdHostOrder);

    // The gateway sends for its own lines only: a line that was heard, created or imported has to
    // be adopted first
    if (!registered)
    {
        ESP_LOGW(TAG, "Alarm Line ID=%lu not registered in Genius Gateway, ignoring.", lineIdHostOrder);
        return ESP_ERR_NOT_FOUND;
    }

    ESP_LOGI(TAG, "Alarm Line ID=%lu matched: '%s'", lineIdHostOrder, lineName.c_str());

    uint32_t lineId = htonl(lineIdHostOrder);

    // Configure transmission parameters based on requested action
    if (action == "line-test-start" || action == "line-test-stop")
    {
        _txWindowUs = ALARMLINES_TX_WINDOW_LONG_US;

        size_t datalen = std::min(sizeof(_packet_base_linetest), sizeof(_txBuffer));
        memcpy(_txBuffer, _packet_base_linetest, datalen);

        // A line test (about 15 minutes, this alarm line). Up to v1.5.0 the gateway sent 0x06
        // here, which is the network test (about 30 minutes) - see GENIUS_TEST_MODE_*.
        if (action == "line-test-start")
            _txBuffer[DATAPOS_LINE_TEST_START_STOP_FLAG] = GENIUS_TEST_MODE_LINE_TEST;
        else
            _txBuffer[DATAPOS_LINE_TEST_START_STOP_FLAG] = GENIUS_TEST_MODE_STOP;

        _txDataLength = datalen;
    }
    else if (action == "fire-alarm-start" || action == "fire-alarm-stop")
    {
        _txWindowUs = ALARMLINES_TX_WINDOW_LONG_US;

        size_t datalen = std::min(sizeof(_packet_base_firealarm), sizeof(_txBuffer));
        memcpy(_txBuffer, _packet_base_firealarm, datalen);
        if (action == "fire-alarm-start")
            _txBuffer[28] = 0x01; // Set fire alarm start flag
        else
            _txBuffer[30] = 0x01; // Set fire alarm end flag

        _txDataLength = datalen;
    }
    else if (action == "commissioning-start")
    {
        // One faithful burst, like a genuine radio module being mounted after a long
        // button-press. All detectors already on this line ID then enter a ~15 min
        // commissioning/ready mode (receiver-side timer) - so no gateway-side "stop".
        _txWindowUs = ALARMLINES_TX_WINDOW_LONG_US;

        size_t datalen = std::min(sizeof(_packet_base_commissioning), sizeof(_txBuffer));
        memcpy(_txBuffer, _packet_base_commissioning, datalen);

        // New Line-ID (#28-31) = the same (existing) line, network byte order like the
        // Line-ID written below. lineId is already htonl(lineIdHostOrder).
        memcpy(&_txBuffer[28], &lineId, sizeof(lineId));

        // Current time (#32-34) from the gateway RTC, as the genuine frame carries.
        time_t now = time(nullptr);
        struct tm tmNow;
        localtime_r(&now, &tmNow);
        _txBuffer[32] = (uint8_t)tmNow.tm_hour;
        _txBuffer[33] = (uint8_t)tmNow.tm_min;
        _txBuffer[34] = (uint8_t)tmNow.tm_sec;

        _txDataLength = datalen;
    }
    else
    {
        ESP_LOGE(TAG, "Unknown action '%s'.", action.c_str());
        return ESP_ERR_INVALID_ARG;
    }

    // Common packet preparation
    memcpy(&_txBuffer[18], &lineId, sizeof(lineId)); // Set line id
    _txBuffer[23] = incPcktSeqNum();                 // Increment and persist sequence number

    // For the line setting (rotary position) of the line: radio modules set to another one would
    // neither accept nor forward the packet
    const uint8_t lineCode = effectiveLineCode(lineIdHostOrder);
    _txBuffer[DATAPOS_GENERAL_DEST_LINE_CODE] = lineCode;
    _txBuffer[DATAPOS_GENERAL_ORIGIN_LINE_CODE] = lineCode;
    _txBuffer[DATAPOS_GENERAL_SENDER_LINE_CODE] = lineCode;
    ESP_LOGI(TAG, "Action '%s' is sent for the line setting %c.%u.", action.c_str(), genius_line_code_letter(lineCode),
             genius_line_code_number(lineCode));

    // Record last action context for MQTT result publishing
    _lastActionLineId = lineIdHostOrder;
    _lastActionType = action;
    _txIsProbeSweep = false;

    ESP_LOGI(TAG, "Action '%s' triggered successfully for line ID %lu ('%s').", action.c_str(), lineIdHostOrder, lineName.c_str());

    // Publish "running" state BEFORE giving the semaphore: once the TX task
    // starts the RF transmission, it interferes with WiFi enough that
    // esp_mqtt_client_enqueue blocks until the TX completes (~3 s). If we
    // publish after the give, this call can land AFTER the tx-task's
    // end-of-TX "Nothing" publish and leave the retained MQTT state stuck on
    // the running value forever.
    String state;
    if (action == "line-test-start")
        state = "Line Test Start";
    else if (action == "line-test-stop")
        state = "Line Test Stop";
    else if (action == "fire-alarm-start")
        state = "Fire Alarm Start";
    else if (action == "fire-alarm-stop")
        state = "Fire Alarm Stop";
    else if (action == "commissioning-start")
        state = "Commissioning Start";
    else
        state = action;

    _publishAlarmLineTransmissionState(lineIdHostOrder, state);

    // Notify any connected Web UI clients so they can show the running
    // spinner even when the trigger came from HA / MQTT / another tab.
    _emitActionStartedEvent(lineIdHostOrder, action);

    // Notify the pending TX task to start the transmission
    if (xSemaphoreGive(_txSemaphore) != pdTRUE)
    {
        _logTxHandoverFailed(action.c_str());
        return ESP_FAIL;
    }

    return ESP_OK;
}

esp_err_t AlarmLinesService::transmitConfigCheckProbe()
{
    // Best-effort guard against overlapping a running TX (the semaphore is the real serializer;
    // this mirrors the codebase's existing _isTransmitting checks).
    if (_cc1101Ctrl != nullptr && _cc1101Ctrl->isRadioOff())
    {
        ESP_LOGW(TAG, "Radio is switched off: ConfigCheckProbe sweep rejected.");
        return ESP_ERR_NOT_ALLOWED;
    }

    if (_isTransmitting)
    {
        ESP_LOGW(TAG, "TX already in progress (step '%s' for %lu ms); ConfigCheckProbe sweep rejected.",
                 _txStepName((TxStep)_txStep.load()), (unsigned long)(millis() - _txStepSince));
        return ESP_ERR_INVALID_STATE;
    }

    _txWindowUs = ALARMLINES_TX_WINDOW_LONG_US;

    size_t datalen = std::min(sizeof(_packet_base_configcheckprobe), sizeof(_txBuffer));
    memcpy(_txBuffer, _packet_base_configcheckprobe, datalen);
    _txDataLength = datalen;

    // Sequence number only (offset 23). The Remaining-TX-Time field (offset 1-2) is written per iteration by the TX
    // loop. No line-ID write: the probe is wildcard/broadcast, Line-ID stays 0xFFFFFFFF.
    _txBuffer[23] = incPcktSeqNum();
    _txIsProbeSweep = true;

    ESP_LOGI(TAG, "ConfigCheckProbe sweep queued (~%d ms window).", ALARMLINES_CONFIGCHECKPROBE_SWEEP_MS);

    if (xSemaphoreGive(_txSemaphore) != pdTRUE)
    {
        _logTxHandoverFailed("ConfigCheckProbe sweep");
        return ESP_FAIL;
    }
    return ESP_OK;
}

// ============================================================================
// Private Methods - HA Sub-device Management
// ============================================================================

void AlarmLinesService::_addAlarmLineSubDevice(uint32_t lineId, const String &lineName)
{
    if (_haDevices.count(lineId))
        return; // already registered

    String deviceId = "genius-alarmline-" + String(lineId);

    HADeviceIdentity identity;
    identity.id = deviceId;
    identity.name = "Alarm Line '" + lineName + "'";
    identity.manufacturer = "Genius Gateway Project";
    identity.model = "Genius Plus X Alarm Line";
    // The page, not a link: the lines are read before the network is up
    identity.configurationPath = "/gateway/alarm-lines";

    auto dev = std::make_unique<HADevice>(_haService, std::move(identity));

    // Register transmission state sensor first so it publishes before buttons.
    // HA evaluates button availability immediately when it receives button config,
    // so the retained sensor state must already be on the broker.
    if (!_txStates.count(lineId))
        _txStates[lineId] = "Nothing";

    auto sensor = std::make_unique<HASensor>(_haService, "transmission",
        [this, lineId]()
        {
            auto it = _txStates.find(lineId);
            return it != _txStates.end() ? it->second : String("Nothing");
        },
        [](JsonObject &c) { c["icon"] = "mdi:radio-tower"; });
    sensor->setName("Current Transmission");
    HASensor *rawSensor = dev->registerDiagnostic(std::move(sensor));

    // Register 5 buttons: line-test start/stop, fire-alarm start/stop, commissioning start
    struct BtnDef
    {
        const char *id;
        const char *name;
        const char *icon;
        const char *action;
    };
    static const BtnDef btns[] = {
        {"linetest-start",     "Start Line Test",     "mdi:map-marker",     "line-test-start"},
        {"linetest-stop",      "Stop Line Test",      "mdi:map-marker-off", "line-test-stop"},
        {"firealarm-start",    "Start Fire Alarm",    "mdi:fire",           "fire-alarm-start"},
        {"firealarm-stop",     "Stop Fire Alarm",     "mdi:fire-off",       "fire-alarm-stop"},
        {"commissioning-start", "Start Commissioning", "mdi:access-point",  "commissioning-start"},
    };

    for (const auto &b : btns)
    {
        String action(b.action); // capture by value
        auto btn = std::make_unique<HAButton>(_haService, b.id,
            [this, lineId, action]() { _triggerAction(lineId, action); });
        btn->setName(b.name).setIcon(b.icon);

        // Buttons are shown as unavailable while a transmission is active.
        // The availability topic is the sensor state topic on this sub-device.
        auto *rawBtn = dev->registerControl(std::move(btn));
        rawBtn->setExtraConfig([this, deviceId](JsonObject &c)
        {
            String txTopic = _haService->getBaseTopic() + "/" + deviceId + "/transmission/state";
            JsonObject availObj = c["availability"].to<JsonArray>().add<JsonObject>();
            availObj["topic"] = txTopic;
            availObj["value_template"] = "{% if value == 'Nothing' %}online{% else %}offline{% endif %}";
            c["availability_mode"] = "all";
        });
    }

    HADevice *rawDev = _haService->addSubDevice(std::move(dev));
    _haDevices[lineId] = {rawDev, rawSensor};

    ESP_LOGI(TAG, "Registered HA sub-device for alarm line ID %lu ('%s')", lineId, lineName.c_str());
}

void AlarmLinesService::_removeAlarmLineSubDevice(uint32_t lineId)
{
    _txStates.erase(lineId);
    _haDevices.erase(lineId);

    String deviceId = "genius-alarmline-" + String(lineId);
    _haService->removeSubDevice(deviceId);

    ESP_LOGI(TAG, "Removed HA sub-device for alarm line ID %lu", lineId);
}

void AlarmLinesService::_syncAlarmLineSubDevices(bool forHttpRequest)
{
    // Lock order: HA registry lock first, state mutex second - see
    // GeniusDevicesService::_syncSmokeDetectorSubDevices().
    HAService::Lock haLock(_haService);
    beginTransaction();

    // Home Assistant is told about a removed line over MQTT. If it cannot be told now, it keeps
    // the line - the answer to the request that removed it says so (see begin()).
    if (forHttpRequest && !_state.deletedLineIds.empty() && _haService->isCutOff())
        _removalNotAnnounced = true;

    // Remove sub-devices for lines deleted via HTTP (populated by AlarmLines::update)
    for (uint32_t id : _state.deletedLineIds)
        _removeAlarmLineSubDevice(id);
    _state.deletedLineIds.clear();

    // Add or refresh sub-devices for current lines
    for (auto &line : _state.lines)
    {
        // Home Assistant is told about registered lines only
        if (!line.registered)
            continue;
        if (!_haDevices.count(line.id))
        {
            // New line - add sub-device
            _addAlarmLineSubDevice(line.id, line.name);
            line.published = true;
        }
        else if (!line.published)
        {
            // Line renamed or otherwise needs refresh - replace sub-device
            _removeAlarmLineSubDevice(line.id);
            _addAlarmLineSubDevice(line.id, line.name);
            line.published = true;
        }
    }

    endTransaction();
}

// ============================================================================
// Private Methods - MQTT State Publishing
// ============================================================================

esp_err_t AlarmLinesService::_publishAlarmLineTransmissionState(uint32_t lineId, const String &state)
{
    _txStates[lineId] = state; // Update cached state (used by sensor ValueReader)

    auto it = _haDevices.find(lineId);
    if (it == _haDevices.end() || it->second.txSensor == nullptr)
    {
        ESP_LOGW(TAG, "_publishAlarmLineTransmissionState: no HA device for line ID %lu", lineId);
        return ESP_ERR_NOT_FOUND;
    }

    if (!_haService->isReady())
    {
        ESP_LOGW(TAG, "_publishAlarmLineTransmissionState: HA not ready (line ID %lu, state '%s')", lineId, state.c_str());
        return ESP_ERR_INVALID_STATE;
    }

    it->second.txSensor->publishState();
    ESP_LOGD(TAG, "_publishAlarmLineTransmissionState: published '%s' for line ID %lu", state.c_str(), lineId);
    return ESP_OK;
}

void AlarmLinesService::_publishLastActionState(bool timedOut)
{
    if (_lastActionLineId == 0 || _lastActionType.length() == 0)
        return;

    _publishAlarmLineTransmissionState(_lastActionLineId, "Nothing");

    ESP_LOGV(TAG, "Published completion state (Nothing) for line ID '%lu', action '%s', timedOut=%d",
             _lastActionLineId, _lastActionType.c_str(), timedOut);
}

// ============================================================================
// Private Methods - Alarm Line Removal
// ============================================================================

esp_err_t AlarmLinesService::_removeAlarmLine(uint32_t id)
{
    if (id == ALARMLINES_ID_NONE)
    {
        ESP_LOGE(TAG, "Cannot remove line: %lu is no valid alarm line ID.", id);
        return ESP_ERR_INVALID_ARG;
    }

    bool removed = false;

    beginTransaction();
    for (auto line = _state.lines.begin(); line != _state.lines.end(); ++line)
    {
        if (line->id == id)
        {
            _state.lines.erase(line);
            removed = true;
            break;
        }
    }
    endTransaction();

    if (!removed)
    {
        ESP_LOGW(TAG, "Alarm line with ID %lu does not exist.", id);
        return ESP_ERR_NOT_FOUND;
    }

    ESP_LOGI(TAG, "Removed alarm line with id %lu", id);

    // Unpublish HA entities for this alarm line (lock order as in _syncAlarmLineSubDevices())
    {
        HAService::Lock haLock(_haService);
        beginTransaction();
        _removeAlarmLineSubDevice(id);
        endTransaction();
    }

    callUpdateHandlers(ALARMLINES_ORIGIN_ID);

    return ESP_OK;
}

// ============================================================================
// Registered lines (NVS)
// ============================================================================

bool AlarmLinesService::_loadRegistered()
{
    _state.registeredIds.clear();

    nvs_handle_t handle;
    esp_err_t err = nvs_open(ALARMLINES_NVS_NAMESPACE, NVS_READONLY, &handle);
    if (err == ESP_ERR_NVS_NOT_FOUND)
        return false; // no entry of this gateway yet
    if (err != ESP_OK)
    {
        // Not readable is not "never stored": nothing is taken over, nothing is registered this time
        ESP_LOGE(TAG, "Registered alarm lines could not be read: %s.", esp_err_to_name(err));
        return true;
    }

    uint8_t initialised = 0;
    err = nvs_get_u8(handle, ALARMLINES_NVS_REG_INIT_KEY, &initialised);
    if (err == ESP_ERR_NVS_NOT_FOUND)
    {
        nvs_close(handle);
        return false;
    }
    if (err != ESP_OK)
    {
        ESP_LOGE(TAG, "Registered alarm lines could not be read: %s.", esp_err_to_name(err));
        nvs_close(handle);
        return true;
    }

    size_t bytes = 0;
    err = nvs_get_blob(handle, ALARMLINES_NVS_REG_LINES_KEY, nullptr, &bytes);
    if (err == ESP_OK && bytes >= sizeof(uint32_t))
    {
        std::vector<uint32_t> ids(bytes / sizeof(uint32_t));
        bytes = ids.size() * sizeof(uint32_t);
        err = nvs_get_blob(handle, ALARMLINES_NVS_REG_LINES_KEY, ids.data(), &bytes);
        if (err == ESP_OK)
            _state.registeredIds = ids;
    }
    if (err != ESP_OK && err != ESP_ERR_NVS_NOT_FOUND)
        ESP_LOGE(TAG, "Registered alarm lines could not be read: %s.", esp_err_to_name(err));
    nvs_close(handle);

    ESP_LOGI(TAG, "%u registered alarm lines.", (unsigned)_state.registeredIds.size());
    return true;
}

esp_err_t AlarmLinesService::_saveRegistered()
{
    beginTransaction();
    const std::vector<uint32_t> ids = _state.registeredIds;
    endTransaction();

    nvs_handle_t handle;
    esp_err_t err = nvs_open(ALARMLINES_NVS_NAMESPACE, NVS_READWRITE, &handle);
    if (err == ESP_OK)
    {
        if (ids.empty())
        {
            err = nvs_erase_key(handle, ALARMLINES_NVS_REG_LINES_KEY);
            if (err == ESP_ERR_NVS_NOT_FOUND)
                err = ESP_OK;
        }
        else
            err = nvs_set_blob(handle, ALARMLINES_NVS_REG_LINES_KEY, ids.data(), ids.size() * sizeof(uint32_t));
        if (err == ESP_OK)
            err = nvs_set_u8(handle, ALARMLINES_NVS_REG_INIT_KEY, 1);
        if (err == ESP_OK)
            err = nvs_commit(handle);
        nvs_close(handle);
    }
    if (err != ESP_OK)
        ESP_LOGE(TAG, "Registered alarm lines could not be stored: %s.", esp_err_to_name(err));
    return err;
}

// ============================================================================
// Adoption
// ============================================================================

static esp_err_t replyRefused(PsychicRequest *request, int code, const char *reason)
{
    JsonDocument doc;
    doc["success"] = false;
    doc["reason"] = reason;
    String body;
    serializeJson(doc, body);
    return request->reply(code, "application/json", body.c_str());
}

void AlarmLinesService::_adoptionToJson(JsonObject root)
{
    const AdoptPhase phase = (AdoptPhase)_adoptPhase.load();
    root["active"] = phase != AdoptPhase::Idle;
    root["state"] = phase == AdoptPhase::Waiting ? "waiting" : phase == AdoptPhase::Ending ? "ending" : "idle";
    root["lineId"] = phase == AdoptPhase::Idle ? 0 : _adoptLineId.load();
    uint32_t secondsLeft = 0;
    if (phase == AdoptPhase::Waiting)
    {
        const uint32_t elapsed = millis() - _adoptSinceMs.load();
        secondsLeft = elapsed < ALARMLINES_ADOPT_WINDOW_MS ? (ALARMLINES_ADOPT_WINDOW_MS - elapsed + 999) / 1000 : 0;
    }
    root["secondsLeft"] = secondsLeft;
}

void AlarmLinesService::_emitAdoptionEvent(uint32_t lineId, const char *state, uint32_t secondsLeft)
{
    JsonDocument jsonDoc;
    JsonObject jsonRoot = jsonDoc.to<JsonObject>();
    jsonRoot["lineId"] = lineId;
    jsonRoot["state"] = state;
    jsonRoot["secondsLeft"] = secondsLeft;
    _eventSocket->emitEvent(ALARMLINES_EVENT_ADOPTION, jsonRoot);
}

esp_err_t AlarmLinesService::_handleAdopt(PsychicRequest *request, JsonVariant &json)
{
    if (!json.is<JsonObject>() || !json["lineId"].is<uint32_t>())
        return replyRefused(request, 400, "Alarm line missing.");
    const uint32_t lineId = json["lineId"].as<uint32_t>();

    bool known = false, registered = false;
    beginTransaction();
    for (const auto &line : _state.lines)
    {
        if (line.id == lineId)
        {
            known = true;
            registered = line.registered;
        }
    }
    endTransaction();
    if (!known)
        return replyRefused(request, 404, "Alarm line not known.");
    if (registered)
        return replyRefused(request, 409, "Alarm line is registered already.");

    if (_cc1101Ctrl != nullptr && _cc1101Ctrl->isRadioOff())
        return replyRefused(request, 409, "Radio is switched off.");
    if (_cc1101Ctrl != nullptr && _cc1101Ctrl->getRadioState() != CC1101_RADIO_OK)
        return replyRefused(request, 409, "Radio not ready.");
    const char *refusal = _adoptionRefusal ? _adoptionRefusal() : nullptr;
    if (refusal != nullptr)
        return replyRefused(request, 409, refusal);

    // One adoption at a time. Asked again for the line that is waiting, its time starts anew.
    uint8_t idle = (uint8_t)AdoptPhase::Idle;
    if (!_adoptPhase.compare_exchange_strong(idle, (uint8_t)AdoptPhase::Waiting) &&
        !(idle == (uint8_t)AdoptPhase::Waiting && _adoptLineId.load() == lineId))
        return replyRefused(request, 409, "Another alarm line is being adopted.");

    _adoptLineId = lineId;
    _adoptProof = false;
    _adoptCancel = false;
    _adoptSinceMs = millis();
    ESP_LOGI(TAG, "Adoption of alarm line %lu started: waiting %lu s for a line test or network test started at one of its smoke detectors.",
             (unsigned long)lineId, (unsigned long)(ALARMLINES_ADOPT_WINDOW_MS / 1000));
    _emitAdoptionEvent(lineId, "waiting", ALARMLINES_ADOPT_WINDOW_MS / 1000);

    PsychicJsonResponse response = PsychicJsonResponse(request, false);
    JsonObject root = response.getRoot();
    root["success"] = true;
    _adoptionToJson(root);
    return response.send();
}

esp_err_t AlarmLinesService::_handleAdoptCancel(PsychicRequest *request)
{
    // Nothing waiting: the caller has what it asked for. An adoption that got its proof stays.
    if (_adoptPhase.load() == (uint8_t)AdoptPhase::Waiting)
        _adoptCancel = true;
    return request->reply(200, "application/json", "{\"success\":true}");
}

esp_err_t AlarmLinesService::_handleAdoptState(PsychicRequest *request)
{
    PsychicJsonResponse response = PsychicJsonResponse(request, false);
    JsonObject root = response.getRoot();
    _adoptionToJson(root);
    return response.send();
}

void AlarmLinesService::testStartHeard(uint32_t lineId, uint8_t lineCode)
{
    if (_adoptPhase.load() != (uint8_t)AdoptPhase::Waiting || _adoptLineId.load() != lineId)
        return;
    _adoptProofCode = lineCode;
    _adoptProof = true;
}

void AlarmLinesService::_registerLine(uint32_t lineId, uint8_t lineCode)
{
    bool found = false;
    beginTransaction();
    for (auto &line : _state.lines)
    {
        if (line.id != lineId)
            continue;
        found = true;
        line.registered = true;
        line.published = false;
        // The test is ended with the line setting of the module that started it
        if (line.lineCodeSource == LCS_AUTOMATIC && genius_line_code_valid(lineCode))
        {
            line.lineCode = lineCode;
            line.lineCodeSource = LCS_PACKET;
        }
    }
    if (found && !_state.isRegistered(lineId))
        _state.registeredIds.push_back(lineId);
    endTransaction();
    if (!found)
        return;

    _saveRegistered();
    ESP_LOGI(TAG, "Alarm line %lu adopted: the start of a test was heard from one of its smoke detectors.",
             (unsigned long)lineId);

    // Persist and refresh the lists. Home Assistant is told by the task that publishes what the
    // packet handling added.
    callUpdateHandlers(ALARMLINES_ORIGIN_ID_PACKET);
    if (_adoptedHook)
        _adoptedHook();
    else
        _syncAlarmLineSubDevices();
}

void AlarmLinesService::_adoptionLoop()
{
    const AdoptPhase phase = (AdoptPhase)_adoptPhase.load();
    if (phase == AdoptPhase::Idle)
        return;

    const uint32_t lineId = _adoptLineId.load();
    const uint32_t elapsed = millis() - _adoptSinceMs.load();

    if (phase == AdoptPhase::Waiting)
    {
        if (_adoptCancel.exchange(false))
        {
            _adoptPhase = (uint8_t)AdoptPhase::Idle;
            ESP_LOGI(TAG, "Adoption of alarm line %lu ended by the user.", (unsigned long)lineId);
            _emitAdoptionEvent(lineId, "cancelled");
            return;
        }
        if (_adoptProof.exchange(false))
        {
            if (!_alarmLineExists(lineId)) // removed while it was waiting
            {
                _adoptPhase = (uint8_t)AdoptPhase::Idle;
                _emitAdoptionEvent(lineId, "cancelled");
                return;
            }
            _registerLine(lineId, _adoptProofCode.load());
            _adoptSinceMs = millis();
            _adoptStopSent = false;
            _adoptPhase = (uint8_t)AdoptPhase::Ending;
            _emitAdoptionEvent(lineId, "adopted");
            return;
        }
        if (elapsed >= ALARMLINES_ADOPT_WINDOW_MS)
        {
            _adoptPhase = (uint8_t)AdoptPhase::Idle;
            ESP_LOGI(TAG, "Adoption of alarm line %lu ended: no test of the line was heard in time.", (unsigned long)lineId);
            _emitAdoptionEvent(lineId, "expired");
        }
        return;
    }

    // The stop is with the transmitter task: the adoption is over when it is off the air
    if (_adoptStopSent.load())
    {
        if (elapsed >= ALARMLINES_ADOPT_STOP_HANDOVER_MS && !_isTransmitting)
            _adoptPhase = (uint8_t)AdoptPhase::Idle;
        return;
    }

    // Adopted: end the test that proved it, once the copies of its start are off the air
    if (elapsed < ALARMLINES_ADOPT_STOP_DELAY_MS)
        return;
    const bool mayRetry = elapsed < ALARMLINES_ADOPT_STOP_DELAY_MS + ALARMLINES_ADOPT_STOP_RETRY_MS;
    if (_isTransmitting && mayRetry)
        return;
    const esp_err_t sent = _triggerAction(lineId, "line-test-stop");
    if (sent == ESP_ERR_INVALID_STATE && mayRetry)
        return;
    if (sent != ESP_OK)
    {
        ESP_LOGW(TAG, "The test of the adopted alarm line %lu could not be ended: %s. It ends by itself.",
                 (unsigned long)lineId, esp_err_to_name(sent));
        _adoptPhase = (uint8_t)AdoptPhase::Idle;
        return;
    }
    _adoptSinceMs = millis();
    _adoptStopSent = true;
}

// ============================================================================
// Public Methods - Packet Sequence Number Management
// ============================================================================

uint8_t AlarmLinesService::incPcktSeqNum()
{
    // Increment the sequence number (with rollover at 255)
    _packet_sequence_number = (_packet_sequence_number + 1) % 256;

    // Persist to NVS
    esp_err_t err = savePcktSeqNum();
    if (err != ESP_OK)
    {
        ESP_LOGE(TAG, "Failed to persist incremented packet sequence number: %s", esp_err_to_name(err));
        // Continue anyway, the in-memory value is still incremented
    }

    return _packet_sequence_number;
}

esp_err_t AlarmLinesService::savePcktSeqNum()
{
    // Persist to NVS
    nvs_handle_t nvs_handle;
    esp_err_t err = nvs_open(ALARMLINES_NVS_NAMESPACE, NVS_READWRITE, &nvs_handle);
    if (err == ESP_OK)
    {
        err = nvs_set_u8(nvs_handle, ALARMLINES_NVS_SEQ_KEY, _packet_sequence_number);
        if (err == ESP_OK)
        {
            err = nvs_commit(nvs_handle);
            if (err == ESP_OK)
            {
                ESP_LOGV(TAG, "Persisted packet sequence number %u to NVS.", _packet_sequence_number);
            }
            else
            {
                ESP_LOGE(TAG, "Failed to commit packet sequence number to NVS: %s", esp_err_to_name(err));
            }
        }
        else
        {
            ESP_LOGE(TAG, "Failed to set packet sequence number in NVS: %s", esp_err_to_name(err));
        }
        nvs_close(nvs_handle);
    }
    else
    {
        ESP_LOGE(TAG, "Failed to open NVS handle for packet sequence number: %s", esp_err_to_name(err));
    }

    return err;
}

esp_err_t AlarmLinesService::loadPcktSeqNum()
{
    nvs_handle_t nvs_handle;
    esp_err_t err = nvs_open(ALARMLINES_NVS_NAMESPACE, NVS_READONLY, &nvs_handle);
    if (err == ESP_OK)
    {
        err = nvs_get_u8(nvs_handle, ALARMLINES_NVS_SEQ_KEY, &_packet_sequence_number);
        if (err == ESP_OK)
        {
            ESP_LOGI(TAG, "Loaded packet sequence number from NVS: %u", _packet_sequence_number);
        }
        else if (err == ESP_ERR_NVS_NOT_FOUND) // First time - initialize to default value
        {
            ESP_LOGI(TAG, "Packet sequence number not found in NVS, creating and initializing it to %u.", ALARMLINES_NVS_SEQ_DEFAULT);
            _packet_sequence_number = ALARMLINES_NVS_SEQ_DEFAULT;
            esp_err_t save_err = savePcktSeqNum();
            if (save_err != ESP_OK)
            {
                ESP_LOGE(TAG, "Failed to save initial packet sequence number: %s", esp_err_to_name(save_err));
                err = save_err;
            }
            else
            {
                err = ESP_OK;
            }
        }
        else // Any other error
        {
            ESP_LOGE(TAG, "Failed to get packet sequence number from NVS: %s.", esp_err_to_name(err));
        }

        nvs_close(nvs_handle);
    }
    else if (err == ESP_ERR_NVS_NOT_FOUND) // NVS namespace not found, create it
    {
        _packet_sequence_number = ALARMLINES_NVS_SEQ_DEFAULT;
        ESP_LOGI(TAG, "NVS namespace '%s' not found, creating and initializing packet sequence number to %u.", ALARMLINES_NVS_NAMESPACE, ALARMLINES_NVS_SEQ_DEFAULT);
        esp_err_t save_err = savePcktSeqNum();
        if (save_err != ESP_OK)
        {
            ESP_LOGE(TAG, "Failed to create NVS namespace and save initial packet sequence number: %s", esp_err_to_name(save_err));
            err = save_err;
        }
        else
        {
            err = ESP_OK;
        }
    }
    else // Any other error
    {
        ESP_LOGE(TAG, "Failed to open NVS handle for reading packet sequence number: %s.", esp_err_to_name(err));
    }

    return err;
}

// ============================================================================
// Private Methods - Settings Management
// ============================================================================

void AlarmLinesService::_updateAlarmPublishingSettingsCache()
{
    if (_alarmPublishingSettings != nullptr)
    {
        _cachedAlarmPublishingSettings = _alarmPublishingSettings->getSettingsCopy();
        ESP_LOGV(TAG, "Updated cached alarm-publishing settings (alarmEnabled: %d, topic: %s)",
                 _cachedAlarmPublishingSettings.alarmEnabled,
                 _cachedAlarmPublishingSettings.alarmTopic.c_str());
    }
}
