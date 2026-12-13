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
#include <string>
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

#define RADIO_SURVEY_PATH "/rest/radio-survey"                  ///< GET: the survey (modules, who hears whom, places, runs, discovery)
#define RADIO_SURVEY_PATH_DISCOVERY RADIO_SURVEY_PATH "/discovery" ///< POST: start a discovery ({lines}: test these lines, no Signal Probe)
#define RADIO_SURVEY_PATH_DISCOVERY_LINES RADIO_SURVEY_PATH "/discovery/lines"       ///< POST: the alarm lines to test after the Signal Probe
#define RADIO_SURVEY_PATH_DISCOVERY_CANCEL RADIO_SURVEY_PATH "/discovery/cancel"     ///< POST: end the discovery now
#define RADIO_SURVEY_PATH_DISCOVERY_END_TEST RADIO_SURVEY_PATH "/discovery/end-test" ///< POST: end a line test the discovery could not end
#define RADIO_SURVEY_PATH_DISCOVERY_DISMISS RADIO_SURVEY_PATH "/discovery/dismiss"   ///< POST: the result of the discovery was read
#define RADIO_SURVEY_PATH_POSITIONS RADIO_SURVEY_PATH "/positions" ///< POST: places on the map set by hand, lock
#define RADIO_SURVEY_PATH_CLEAR RADIO_SURVEY_PATH "/clear"      ///< POST: forget what was heard
#define RADIO_SURVEY_PATH_FORGET RADIO_SURVEY_PATH "/forget"    ///< POST: forget one radio module

#define RADIO_SURVEY_EVENT "radio-survey" ///< WebSocket event: progress of a discovery, changes of the survey

/// How long the line test of a discovery listens before the gateway ends the test. The radio
/// modules probe each other during the first minute after the start of a test.
#define RADIO_SURVEY_RUN_MS 90000

/// How long a discovery waits for the choice of the alarm lines to test after its Signal Probe.
/// Without an answer it ends after the Signal Probe.
#define RADIO_SURVEY_CHOOSE_MS 600000

/// The smoke detectors end a line test by themselves after about this long
#define RADIO_SURVEY_LINE_TEST_MS 900000

/// Pause between the line tests of a discovery
#define RADIO_SURVEY_LINE_PAUSE_MS 2000

/// Alarm lines one discovery tests at most
#define RADIO_SURVEY_MAX_DISCOVERY_LINES 16

/// Stack of the survey task: it sends the events and runs the discovery
#define RADIO_SURVEY_TASK_STACK 6144

/// What the packet handling adds to the survey is written by the writer task, at the latest this
/// long after the first change that is not on flash yet.
#define RADIO_SURVEY_PERSISTENCE_MAX_DELAY_MS 5000

/// Changes of the survey are announced to the web clients at most this often
#define RADIO_SURVEY_CHANGE_EVENT_DELAY_MS 2000

#define RADIO_SURVEY_ORIGIN_PACKET "radio-survey-packet" ///< Change taken from a radio packet
#define RADIO_SURVEY_ORIGIN_REQUEST "radio-survey-request" ///< Change asked for over REST
#define RADIO_SURVEY_ORIGIN_RUN "radio-survey-run"       ///< A guided line test ended
#define RADIO_SURVEY_ORIGIN_OPEN_TEST "radio-survey-open" ///< A line test was started or ended: written at once
#define RADIO_SURVEY_ORIGIN_RESULT "radio-survey-result"  ///< The result of a discovery changed: written at once

/// A radio module that answered the Signal Probe of a discovery
struct RadioSurveyResponder
{
    uint32_t sn = 0;
    uint32_t lineId = 0;   ///< Its alarm line
    uint8_t lineCode = 0;  ///< Its line setting
    int8_t rssi = 0;       ///< How well the gateway heard it, in dBm
    int8_t gwRssi = 0;     ///< How well it heard the Signal Probe, in dBm, as it told (0: not told)
    bool known = false;    ///< It belongs to a smoke detector of the gateway
};

/// What a discovery needs of the gateway: the Signal Probe the gateway owns, the alarm state,
/// the smoke detectors. Set before begin().
struct RadioSurveyHooks
{
    uint32_t probeMs = 0;                                              ///< How long a Signal Probe takes
    std::function<const char *()> startProbe;                          ///< Starts one: nullptr, or why it cannot
    std::function<void()> cancelProbe;                                 ///< Ends it without a result
    std::function<bool()> probeActive;                                 ///< A Signal Probe is under way
    std::function<bool(std::vector<RadioSurveyResponder> &)> probeAnswers; ///< Its answers so far; false once it ended
    std::function<bool()> alarming;                                    ///< A smoke detector is alarming
    std::function<bool(uint32_t)> registered;                          ///< The radio module belongs to a smoke detector of the gateway
};

class RadioSurveyService : public StatefulService<RadioSurveyMap>
{
public:
    RadioSurveyService(ESP32SvelteKit *sveltekit, AlarmLinesService *alarmLines, CC1101Controller *cc1101Ctrl);

    void begin();

    void setHooks(const RadioSurveyHooks &hooks) { _hooks = hooks; }

    /// A discovery is under way: its Signal Probe, the choice of the lines, its line tests
    bool isRunning() const { return _discoveryActive.load(); }

    /* ---- For the task that handles the radio packets. None of these waits for the flash or for
     *      a web client: a change is marked for the writer task and announced by the survey task. ---- */

    /// A CommissioningProbe request was received: its sender takes part in a test - during a line
    /// test of a discovery, in that of the line under test. `sequence` tells a new request from the
    /// repetitions of one.
    void probeRequest(uint32_t requesterSn, bool direct, int8_t rssi, uint8_t lineCode, uint8_t sequence);

    /// A CommissioningProbe response was received: `hearerSn` heard the request of `requesterSn`.
    /// The requester takes part in the test. The hearer need not: every module that hears a request
    /// answers it, a neighbour's as well.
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

    /// A module answered a Signal Probe of a gateway: how well this gateway hears it. `level`: how
    /// well the module heard the probe, as its answer tells - 0 unless the probe was this gateway's.
    void signalProbeResponse(uint32_t sn, bool direct, int8_t rssi, uint32_t lineId, uint8_t lineCode, int8_t level);

    /// A module named its alarm line in a frame of its own (kept for modules of the survey only)
    void learnLine(uint32_t sn, uint32_t lineId);

    /// The survey as JSON - the layout of the file and of the REST answer
    static void mapToJson(RadioSurveyMap &map, JsonObject &root);
    /// The survey from the JSON of the file
    static StateUpdateResult mapFromJson(JsonObject &root, RadioSurveyMap &map, const String &originId);

private:
    static constexpr const char *TAG = "RadioSurvey";

    static constexpr uint32_t NOTIFY_CHANGED = 0x01;   ///< Survey task: the survey changed, tell the web clients
    static constexpr uint32_t NOTIFY_DISCOVERY = 0x02; ///< Survey task: a discovery was started

    /// Where a discovery is
    enum class Step : uint8_t
    {
        Idle,       ///< None, or its result was read
        Probe,      ///< Its Signal Probe is under way
        Choose,     ///< It waits for the choice of the alarm lines to test
        Lines,      ///< Its line tests are under way
        AlarmWait,  ///< An alarm stopped it; the line test is ended once the alarm is over
        Done,       ///< It ran to its end (a line may have failed: see the lines)
        Cancelled,  ///< Ended by the user
        Failed,     ///< It could not go on
        Alarm,      ///< An alarm stopped it
        Interrupted ///< The gateway restarted during a line test
    };

    /// How the line test of one alarm line went
    enum class LineStep : uint8_t
    {
        Waiting, ///< Not yet started
        Running, ///< Under way
        Done,    ///< Ran its full time; its result replaced the earlier one
        Stopped, ///< Ended early by the user
        Failed,  ///< Could not be started, or the radio was switched off
        Alarm,   ///< Stopped by an alarm
        Skipped  ///< Not started: the discovery ended before
    };

    struct DiscoveryLine
    {
        uint32_t lineId = 0;
        uint8_t lineCode = 0;    ///< Line setting the test is sent with
        bool registered = false; ///< An alarm line of the gateway (else one the Signal Probe found)
        LineStep step = LineStep::Waiting;
        std::string reason;      ///< Why it failed (empty: it did not)
        bool started = false;    ///< Its test was sent
        bool endSent = false;    ///< ... and its end as well
        uint32_t startedAt = 0;  ///< Epoch seconds of the start, 0: clock was not set
        int64_t startedUs = 0;   ///< esp_timer time of the start, 0: before the restart of the gateway
        uint16_t run = 0;        ///< Its guided run
        uint16_t modules = 0;    ///< Modules of the line heard in it
        uint16_t others = 0;     ///< Modules of other installations that answered them
        uint16_t links = 0;      ///< "A hears B" seen in it
        std::vector<uint32_t> heard; ///< The modules heard in it, the others included, once it ended
    };

    struct Discovery
    {
        uint16_t id = 0;              ///< Counts the discoveries (a kept result goes on with its number)
        Step step = Step::Idle;
        std::string reason;           ///< Why it failed or was stopped (empty: no reason)
        bool withProbe = false;       ///< It started with a Signal Probe
        uint32_t startedAt = 0;       ///< Epoch seconds, 0: clock was not set
        int64_t stepStartedUs = 0;    ///< esp_timer time the step began
        uint32_t stepMs = 0;          ///< How long the step takes (0: open)
        uint16_t probeRun = 0;        ///< Run the answers of the Signal Probe are counted in
        std::vector<RadioSurveyResponder> responders; ///< Who answered the Signal Probe
        std::vector<DiscoveryLine> lines;             ///< The alarm lines to test, in this order
        int current = -1;             ///< Index of the line under test
    };

    PsychicHttpServer *_server;
    SecurityManager *_securityManager;
    EventSocket *_eventSocket;
    AlarmLinesService *_alarmLines;
    CC1101Controller *_cc1101Ctrl;
    FSPersistence<RadioSurveyMap> _fsPersistence;
    RadioSurveyHooks _hooks;

    TaskHandle_t _taskHandle = nullptr;
    std::atomic<size_t> _moduleCount{0};      ///< Modules in the survey - lets learnLine() leave without the lock
    std::atomic<uint16_t> _runId{0};          ///< Run the frames received now are counted in, 0: none
    std::atomic<uint32_t> _runLine{0};        ///< Alarm line of the line test under way, 0: none
    uint16_t _runCounter = 0;                 ///< The last run number given out since the start

    SemaphoreHandle_t _discoveryMutex = nullptr; ///< Guards _discovery
    Discovery _discovery;
    std::atomic<bool> _discoveryActive{false};  ///< Probe, Choose, Lines or AlarmWait
    std::atomic<bool> _cancelRequested{false};  ///< The user ended the discovery
    std::atomic<bool> _linesChosen{false};      ///< The lines to test were chosen

    static RadioSurveyTime _now();

    /// Apply an observation of the packet handling and have it written / announced as needed
    void _record(const std::function<uint8_t(RadioSurveyMap &)> &observation);

    esp_err_t _handleGet(PsychicRequest *request);
    esp_err_t _handleStartDiscovery(PsychicRequest *request, JsonVariant &json);
    esp_err_t _handleChooseLines(PsychicRequest *request, JsonVariant &json);
    esp_err_t _handleCancelDiscovery(PsychicRequest *request);
    esp_err_t _handleEndTest(PsychicRequest *request, JsonVariant &json);
    esp_err_t _handleDismiss(PsychicRequest *request);
    esp_err_t _handlePositions(PsychicRequest *request, JsonVariant &json);
    esp_err_t _handleClear(PsychicRequest *request);
    esp_err_t _handleForget(PsychicRequest *request, JsonVariant &json);

    /// Why a discovery must not start now, or nullptr
    const char *_startRefusal();
    /// The alarm lines of the body as lines of a discovery: nullptr, or why they cannot be tested.
    /// The line setting of a line the gateway does not have is taken from the answers of the last
    /// Signal Probe, else from the survey.
    const char *_linesFromJson(JsonVariant lines, std::vector<DiscoveryLine> &out);
    /// The line setting of a line the gateway does not have, as its modules told it
    bool _surveyLineCode(uint32_t lineId, uint8_t &lineCode);
    uint16_t _nextRun();

    /// The discovery as JSON. `live`: with the times that run on (for the web clients); else as its
    /// result is kept on flash.
    void _discoveryToJson(JsonObject root, bool live = true);
    /// A result kept on flash as the discovery; false if there is none or it is not one
    bool _discoveryFromJson(JsonObject root);
    /// Keep the result of the discovery that is over on flash, or forget it once it is put away
    void _keepResult();
    void _emit(const char *phase);
    void _emitDiscovery();
    void _setStep(Step step, uint32_t stepMs = 0, const char *reason = nullptr);
    void _finish(Step step, const char *reason = nullptr);
    /// Wait `ms` in short slices; false as soon as the discovery has to stop
    bool _wait(uint32_t ms, const char *&why);
    /// Something that stops the discovery now: the user, an alarm, the radio. nullptr if none.
    const char *_stopReason();
    void _setOpenTest(uint32_t lineId, uint8_t lineCode, uint32_t time);
    /// Send the end of a line test, trying again while the radio is busy. `waitForAir`: return once
    /// the frame is out.
    bool _sendEnd(uint32_t lineId, uint8_t lineCode, int attempts, bool waitForAir);
    void _discover();
    /// The line test of one line: Step::Lines to go on, else the step the discovery ends with (why: the reason)
    Step _testLine(size_t index, const char *&why);
    void _task();
    static void _taskImpl(void *_this) { static_cast<RadioSurveyService *>(_this)->_task(); }
};
