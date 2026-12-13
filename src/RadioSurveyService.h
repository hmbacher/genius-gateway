/**
 * @file RadioSurveyService.h
 * @brief Radio survey: collects which radio module hears which, keeps it and runs a guided line test
 *
 * @copyright Copyright (c) 2024-2026 Genius Gateway Project
 * @license AGPL-3.0 with Commons Clause
 *
 * This file is part of Genius Gateway.
 *
 * See https://github.com/hmbacher/genius-gateway/blob/main/LICENSE for details.
 */

#pragma once

#include <atomic>
#include <functional>
#include <ESP32SvelteKit.h>
#include <EventSocket.h>
#include <FSPersistence.h>
#include <PsychicHttp.h>
#include <SecurityManager.h>
#include <StatefulService.h>
#include <AlarmLinesService.h>
#include <CC1101Controller.h>
#include <RadioSurveyMap.h>

#define RADIO_SURVEY_FILE "/config/radio-survey.json" ///< Where the survey is kept
#define RADIO_SURVEY_FILE_VERSION 1                   ///< Layout of that file

#define RADIO_SURVEY_PATH "/rest/radio-survey"                  ///< GET: the survey (modules, who hears whom, places, runs)
#define RADIO_SURVEY_PATH_RUN RADIO_SURVEY_PATH "/run"          ///< POST: start a guided line test of one alarm line
#define RADIO_SURVEY_PATH_RUN_STOP RADIO_SURVEY_PATH "/run/stop" ///< POST: end the guided line test now
#define RADIO_SURVEY_PATH_POSITIONS RADIO_SURVEY_PATH "/positions" ///< POST: places on the map set by hand, lock
#define RADIO_SURVEY_PATH_CLEAR RADIO_SURVEY_PATH "/clear"      ///< POST: forget what was heard
#define RADIO_SURVEY_PATH_FORGET RADIO_SURVEY_PATH "/forget"    ///< POST: forget one radio module

#define RADIO_SURVEY_EVENT "radio-survey" ///< WebSocket event: progress of a guided line test, changes of the survey

/// How long a guided line test listens before the gateway ends the test. The radio modules
/// probe each other during the first minute after the start of a test.
#define RADIO_SURVEY_RUN_MS 90000

/// Stack of the survey task: it sends the events, starts and ends the guided line test
#define RADIO_SURVEY_TASK_STACK 6144

/// What the packet handling adds to the survey is written by the writer task, at the latest this
/// long after the first change that is not on flash yet.
#define RADIO_SURVEY_PERSISTENCE_MAX_DELAY_MS 5000

/// Changes of the survey are announced to the web clients at most this often
#define RADIO_SURVEY_CHANGE_EVENT_DELAY_MS 2000

#define RADIO_SURVEY_ORIGIN_PACKET "radio-survey-packet" ///< Change taken from a radio packet
#define RADIO_SURVEY_ORIGIN_REQUEST "radio-survey-request" ///< Change asked for over REST
#define RADIO_SURVEY_ORIGIN_RUN "radio-survey-run"       ///< A guided line test ended

class RadioSurveyService : public StatefulService<RadioSurveyMap>
{
public:
    RadioSurveyService(ESP32SvelteKit *sveltekit, AlarmLinesService *alarmLines, CC1101Controller *cc1101Ctrl);

    void begin();

    /**
     * @brief Says why a guided line test must not start now, or nullptr if it may
     *
     * Asked in the task of the HTTP request.
     */
    void setRunGuard(std::function<const char *()> guard) { _runGuard = guard; }

    /// A guided line test is under way (from its start to the end of the frame that stops the test)
    bool isRunning() const { return _runActive.load(); }

    /* ---- For the task that handles the radio packets. None of these waits for the flash or for
     *      a web client: a change is marked for the writer task and announced by the survey task. ---- */

    /// A CommissioningProbe request was received: its sender takes part in a test. A module asks
    /// again until it got an answer; `sequence` tells a new request from the repetitions of one.
    void probeRequest(uint32_t requesterSn, bool direct, int8_t rssi, uint8_t lineCode, uint8_t sequence);

    /// A CommissioningProbe response was received: `hearerSn` heard the request of `requesterSn`
    void probeResponse(uint32_t hearerSn, uint32_t requesterSn, bool direct, int8_t rssi, uint8_t lineCode);

    /// A frame of `originSn` was received as `forwarderSn` passed it on, and that module had it
    /// from the originator itself (first hop): it hears the originator. Any frame will do.
    void passedOn(uint32_t forwarderSn, uint32_t originSn, int8_t rssi, uint8_t lineCode);

    /// Radio link supervision: the daily series of a module - how well this gateway hears it
    void supervisionSeries(uint32_t sn, bool direct, int8_t rssi, uint8_t lineCode);

    /// Radio link supervision: `reporterSn` does not hear `missingSn` any more
    void moduleMissing(uint32_t reporterSn, uint32_t missingSn);

    /// Radio link supervision: `confirmingSn` hears `presentSn`, which another module misses
    void modulePresent(uint32_t confirmingSn, uint32_t presentSn);

    /// A module answered a Signal Probe of a gateway: how well this gateway hears it
    void signalProbeResponse(uint32_t sn, bool direct, int8_t rssi, uint32_t lineId, uint8_t lineCode);

    /// A module named its alarm line in a frame of its own (kept for modules of the survey only)
    void learnLine(uint32_t sn, uint32_t lineId);

    /// The survey as JSON - the layout of the file and of the REST answer
    static void mapToJson(RadioSurveyMap &map, JsonObject &root);
    /// The survey from the JSON of the file
    static StateUpdateResult mapFromJson(JsonObject &root, RadioSurveyMap &map, const String &originId);

private:
    static constexpr const char *TAG = "RadioSurvey";

    static constexpr uint32_t NOTIFY_CHANGED = 0x01; ///< Survey task: the survey changed, tell the web clients
    static constexpr uint32_t NOTIFY_RUN = 0x02;     ///< Survey task: a guided line test was started

    PsychicHttpServer *_server;
    SecurityManager *_securityManager;
    EventSocket *_eventSocket;
    AlarmLinesService *_alarmLines;
    CC1101Controller *_cc1101Ctrl;
    FSPersistence<RadioSurveyMap> _fsPersistence;
    std::function<const char *()> _runGuard;

    TaskHandle_t _taskHandle = nullptr;
    std::atomic<size_t> _moduleCount{0};  ///< Modules in the survey - lets learnLine() leave without the lock
    std::atomic<bool> _runActive{false};  ///< A guided line test is under way
    std::atomic<bool> _runStop{false};    ///< ... and was asked to end now
    std::atomic<uint16_t> _runId{0};      ///< Its number while it collects, 0 otherwise
    uint16_t _runCounter = 0;             ///< Number of the last guided line test since the start
    uint32_t _runLineId = 0;              ///< Alarm line of the guided line test
    int64_t _runStartedUs = 0;            ///< esp_timer time of its start

    static RadioSurveyTime _now();

    /// Apply an observation of the packet handling and have it written / announced as needed
    void _record(const std::function<uint8_t(RadioSurveyMap &)> &observation);

    esp_err_t _handleGet(PsychicRequest *request);
    esp_err_t _handleStartRun(PsychicRequest *request, JsonVariant &json);
    esp_err_t _handleStopRun(PsychicRequest *request);
    esp_err_t _handlePositions(PsychicRequest *request, JsonVariant &json);
    esp_err_t _handleClear(PsychicRequest *request);
    esp_err_t _handleForget(PsychicRequest *request, JsonVariant &json);

    void _runToJson(JsonObject run);
    void _emit(const char *phase, bool withRun, bool stopSent = true);
    void _run();
    void _task();
    static void _taskImpl(void *_this) { static_cast<RadioSurveyService *>(_this)->_task(); }
};
