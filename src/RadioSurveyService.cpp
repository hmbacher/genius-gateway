/**
 * @file RadioSurveyService.cpp
 * @brief Implementation of the radio survey service
 *
 * @copyright Copyright (c) 2024-2026 Genius Gateway Project
 * @license AGPL-3.0 with Commons Clause
 *
 * This file is part of Genius Gateway.
 *
 * See https://github.com/hmbacher/genius-gateway/blob/main/LICENSE for details.
 */

#include <RadioSurveyService.h>
#include <GeniusDeviceStatus.h>
#include <esp_timer.h>
#include <algorithm>

RadioSurveyService::RadioSurveyService(ESP32SvelteKit *sveltekit, AlarmLinesService *alarmLines, CC1101Controller *cc1101Ctrl)
    : _server(sveltekit->getServer()),
      _securityManager(sveltekit->getSecurityManager()),
      _eventSocket(sveltekit->getSocket()),
      _alarmLines(alarmLines),
      _cc1101Ctrl(cc1101Ctrl),
      _fsPersistence(RadioSurveyService::mapToJson, RadioSurveyService::mapFromJson, this, sveltekit->getFS(), RADIO_SURVEY_FILE)
{
    _discoveryMutex = xSemaphoreCreateMutex();
}

void RadioSurveyService::begin()
{
    // Its event is registered by the gateway, before the services that read large files
    _fsPersistence.readFromFS();
    RadioSurveyOpenTest open;
    std::string kept;
    read([&](RadioSurveyMap &map)
         {
             _moduleCount = map.modules.size();
             open = map.openTest;
             kept = map.result; });

    /* Nobody waits for this file: what a radio packet adds must not hold up the packet handling,
     * and a module moved on the map is sent place by place. The writer task writes it. That a line
     * test was started and the result of a discovery are written at once: a restart right after
     * must not forget them. */
    _fsPersistence.setWriteModeResolver([](const String &originId)
                                        { return originId == RADIO_SURVEY_ORIGIN_OPEN_TEST || originId == RADIO_SURVEY_ORIGIN_RESULT
                                                     ? FSWriteMode::DEFERRED_AT_ONCE
                                                     : FSWriteMode::DEFERRED; },
                                        RADIO_SURVEY_PERSISTENCE_MAX_DELAY_MS);

    // The result of the last discovery is shown until it is put away, after a restart as well
    bool restored = false;
    if (!kept.empty())
    {
        JsonDocument doc;
        restored = !deserializeJson(doc, kept) && _discoveryFromJson(doc.as<JsonObject>());
        if (!restored)
            ESP_LOGW(TAG, "The kept result of the last discovery could not be read.");
    }

    // A line test the gateway started before its restart was not ended: the smoke detectors of the
    // line may still be in the test. The page offers to end it - in the kept result, if it is one
    // of its lines.
    bool inResult = false;
    if (open.lineId != 0 && restored)
        for (const DiscoveryLine &line : _discovery.lines)
            inResult = inResult || (line.lineId == open.lineId && line.started && !line.endSent);
    if (open.lineId != 0 && !inResult)
    {
        const uint16_t id = restored ? _discovery.id + 1 : 1;
        _discovery = Discovery();
        DiscoveryLine line;
        line.lineId = open.lineId;
        line.lineCode = open.lineCode;
        line.registered = _alarmLines->hasLine(open.lineId);
        line.step = LineStep::Failed;
        line.reason = "The gateway restarted during the test.";
        line.started = true;
        line.startedAt = open.time;
        _discovery.id = id;
        _discovery.step = Step::Interrupted;
        _discovery.reason = "The gateway restarted during the discovery.";
        _discovery.lines.push_back(line);
        _discovery.current = 0;
        ESP_LOGW(TAG, "The line test of alarm line %lu was not ended before the restart.", (unsigned long)open.lineId);
        _keepResult(); // shown after the next restart as well, until it is put away
    }

    xTaskCreatePinnedToCore(_taskImpl, "radio-survey", RADIO_SURVEY_TASK_STACK, this, 5, &_taskHandle, ESP32SVELTEKIT_RUNNING_CORE);

    _server->on(RADIO_SURVEY_PATH, HTTP_GET,
                _securityManager->wrapRequest(std::bind(&RadioSurveyService::_handleGet, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_ADMIN));
    _server->on(RADIO_SURVEY_PATH_DISCOVERY, HTTP_POST,
                _securityManager->wrapCallback(std::bind(&RadioSurveyService::_handleStartDiscovery, this, std::placeholders::_1, std::placeholders::_2),
                                               AuthenticationPredicates::IS_ADMIN));
    _server->on(RADIO_SURVEY_PATH_DISCOVERY_LINES, HTTP_POST,
                _securityManager->wrapCallback(std::bind(&RadioSurveyService::_handleChooseLines, this, std::placeholders::_1, std::placeholders::_2),
                                               AuthenticationPredicates::IS_ADMIN));
    _server->on(RADIO_SURVEY_PATH_DISCOVERY_CANCEL, HTTP_POST,
                _securityManager->wrapRequest(std::bind(&RadioSurveyService::_handleCancelDiscovery, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_ADMIN));
    _server->on(RADIO_SURVEY_PATH_DISCOVERY_END_TEST, HTTP_POST,
                _securityManager->wrapCallback(std::bind(&RadioSurveyService::_handleEndTest, this, std::placeholders::_1, std::placeholders::_2),
                                               AuthenticationPredicates::IS_ADMIN));
    _server->on(RADIO_SURVEY_PATH_DISCOVERY_DISMISS, HTTP_POST,
                _securityManager->wrapRequest(std::bind(&RadioSurveyService::_handleDismiss, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_ADMIN));
    _server->on(RADIO_SURVEY_PATH_POSITIONS, HTTP_POST,
                _securityManager->wrapCallback(std::bind(&RadioSurveyService::_handlePositions, this, std::placeholders::_1, std::placeholders::_2),
                                               AuthenticationPredicates::IS_ADMIN));
    _server->on(RADIO_SURVEY_PATH_CLEAR, HTTP_POST,
                _securityManager->wrapRequest(std::bind(&RadioSurveyService::_handleClear, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_ADMIN));
    _server->on(RADIO_SURVEY_PATH_FORGET, HTTP_POST,
                _securityManager->wrapCallback(std::bind(&RadioSurveyService::_handleForget, this, std::placeholders::_1, std::placeholders::_2),
                                               AuthenticationPredicates::IS_ADMIN));
}

// ============================================================================
// The survey as JSON: the file and the REST answer share the layout
// ============================================================================

void RadioSurveyService::mapToJson(RadioSurveyMap &map, JsonObject &root)
{
    root["version"] = RADIO_SURVEY_FILE_VERSION;
    root["locked"] = map.locked;

    JsonArray modules = root["modules"].to<JsonArray>();
    for (const RadioSurveyModule &module : map.modules)
    {
        JsonObject entry = modules.add<JsonObject>();
        entry["sn"] = module.sn;
        if (module.lineId != 0)
            entry["line"] = module.lineId;
        if (module.hasLineCode)
            entry["code"] = module.lineCode;
        if (module.rssi != 0)
        {
            entry["rssi"] = module.rssi;
            entry["rssiTime"] = module.rssiTime;
        }
        if (module.gwRssi != 0)
        {
            entry["gwRssi"] = module.gwRssi;
            entry["gwRssiTime"] = module.gwRssiTime;
        }
        entry["seen"] = module.seen;
        if (module.asked != 0)
            entry["asked"] = module.asked;

        // Whom this module hears: [serial, when, what it is known from]
        JsonArray hears = entry["hears"].to<JsonArray>();
        for (const RadioSurveyLink &link : map.links)
        {
            if (link.hearer != module.sn || link.missing)
                continue;
            JsonArray pair = hears.add<JsonArray>();
            pair.add(link.heard);
            pair.add(link.seen);
            pair.add(link.how);
        }
        // Whom it reported as missing: [serial, when]. Left out while it misses nobody.
        JsonArray misses;
        for (const RadioSurveyLink &link : map.links)
        {
            if (link.hearer != module.sn || !link.missing)
                continue;
            if (misses.isNull())
                misses = entry["misses"].to<JsonArray>();
            JsonArray pair = misses.add<JsonArray>();
            pair.add(link.heard);
            pair.add(link.missingTime);
        }
    }

    JsonArray positions = root["positions"].to<JsonArray>();
    for (const RadioSurveyPosition &position : map.positions)
    {
        JsonObject entry = positions.add<JsonObject>();
        entry["sn"] = position.sn;
        entry["x"] = position.x;
        entry["y"] = position.y;
    }

    JsonArray runs = root["runs"].to<JsonArray>();
    for (const RadioSurveyRun &run : map.runs)
    {
        JsonObject entry = runs.add<JsonObject>();
        entry["line"] = run.lineId;
        entry["time"] = run.time;
        entry["modules"] = run.modules;
        entry["links"] = run.links;
    }

    if (map.openTest.lineId != 0)
    {
        JsonObject open = root["openTest"].to<JsonObject>();
        open["line"] = map.openTest.lineId;
        open["code"] = map.openTest.lineCode;
        open["time"] = map.openTest.time;
    }
    if (!map.result.empty())
        root["result"] = serialized(map.result);
}

StateUpdateResult RadioSurveyService::mapFromJson(JsonObject &root, RadioSurveyMap &map, const String &originId)
{
    // Read from the file only. A file of a layout this firmware does not know is left out.
    RadioSurveyMap loaded;
    if ((root["version"] | 0) == RADIO_SURVEY_FILE_VERSION)
    {
        loaded.locked = root["locked"] | false;

        for (JsonObject entry : root["modules"].as<JsonArray>())
        {
            const uint32_t sn = entry["sn"] | 0u;
            if (!RadioSurveyMap::isModule(sn) || loaded.find(sn) != nullptr || loaded.modules.size() >= RADIO_SURVEY_MAX_MODULES)
                continue;
            RadioSurveyModule module;
            module.sn = sn;
            module.lineId = entry["line"] | 0u;
            module.hasLineCode = entry["code"].is<uint8_t>();
            module.lineCode = entry["code"] | 0;
            module.rssi = entry["rssi"] | 0;
            module.rssiTime = entry["rssiTime"] | 0u;
            const int gwRssi = entry["gwRssi"] | 0;
            if (gwRssi < 0 && gwRssi > INT8_MIN)
            {
                module.gwRssi = (int8_t)gwRssi;
                module.gwRssiTime = entry["gwRssiTime"] | 0u;
            }
            module.seen = entry["seen"] | 0u;
            module.asked = entry["asked"] | 0;
            loaded.modules.push_back(module);
        }
        // The links after all modules: a link is kept only between modules of the survey
        for (JsonObject entry : root["modules"].as<JsonArray>())
        {
            const uint32_t sn = entry["sn"] | 0u;
            if (loaded.find(sn) == nullptr)
                continue;
            for (JsonArray pair : entry["hears"].as<JsonArray>())
            {
                const uint32_t heard = pair[0] | 0u;
                if (heard == sn || loaded.find(heard) == nullptr || loaded.links.size() >= RADIO_SURVEY_MAX_LINKS)
                    continue;
                RadioSurveyLink link;
                link.hearer = sn;
                link.heard = heard;
                link.seen = pair[1] | 0u;
                link.how = (pair[2] | RADIO_SURVEY_BY_PROBE) & RADIO_SURVEY_BY_ANY;
                if (link.how == 0)
                    link.how = RADIO_SURVEY_BY_PROBE;
                loaded.links.push_back(link);
            }
            for (JsonArray pair : entry["misses"].as<JsonArray>())
            {
                const uint32_t missing = pair[0] | 0u;
                if (missing == sn || loaded.find(missing) == nullptr || loaded.links.size() >= RADIO_SURVEY_MAX_LINKS)
                    continue;
                bool known = false;
                for (const RadioSurveyLink &other : loaded.links)
                    known = known || (other.hearer == sn && other.heard == missing);
                if (known)
                    continue; // a module is heard or missed, not both
                RadioSurveyLink link;
                link.hearer = sn;
                link.heard = missing;
                link.missing = true;
                link.missingTime = pair[1] | 0u;
                loaded.links.push_back(link);
            }
        }
        for (JsonObject entry : root["positions"].as<JsonArray>())
            loaded.setPosition(entry["sn"] | 0u, entry["x"] | 0, entry["y"] | 0);
        for (JsonObject entry : root["runs"].as<JsonArray>())
        {
            if (loaded.runs.size() >= RADIO_SURVEY_MAX_RUNS)
                break;
            RadioSurveyRun run;
            run.lineId = entry["line"] | 0u;
            run.time = entry["time"] | 0u;
            run.modules = entry["modules"] | 0;
            run.links = entry["links"] | 0;
            loaded.runs.push_back(run);
        }
        JsonObject open = root["openTest"].as<JsonObject>();
        const uint32_t openLine = open["line"] | 0u;
        if (RadioSurveyMap::isLine(openLine) && genius_line_code_valid(open["code"] | 0))
        {
            loaded.openTest.lineId = openLine;
            loaded.openTest.lineCode = open["code"] | 0;
            loaded.openTest.time = open["time"] | 0u;
        }
        if (root["result"].is<JsonObject>())
            serializeJson(root["result"], loaded.result);
        loaded.leftOut = false;
    }

    map = loaded;
    return StateUpdateResult::CHANGED;
}

// ============================================================================
// What the radio packets say (packet handling task)
// ============================================================================

RadioSurveyTime RadioSurveyService::_now()
{
    RadioSurveyTime when;
    const time_t now = time(nullptr);
    when.now = geniusTimeValid(now) ? (uint32_t)now : 0;
    when.uptime = (uint32_t)(esp_timer_get_time() / 1000000LL) + 1;
    return when;
}

void RadioSurveyService::_record(const std::function<uint8_t(RadioSurveyMap &)> &observation)
{
    uint8_t result = 0;
    update([&](RadioSurveyMap &map)
           {
               result = observation(map);
               _moduleCount = map.modules.size();
               return (result & RADIO_SURVEY_CHANGED) ? StateUpdateResult::CHANGED
                                                      : StateUpdateResult::UNCHANGED; },
           RADIO_SURVEY_ORIGIN_PACKET);

    // The web clients are told by the survey task. During a guided line test its progress events
    // carry the counts anyway.
    if ((result & RADIO_SURVEY_CHANGED) && _taskHandle != nullptr)
        xTaskNotify(_taskHandle, NOTIFY_CHANGED, eSetBits);
}

void RadioSurveyService::probeRequest(uint32_t requesterSn, bool direct, int8_t rssi, uint8_t lineCode, uint8_t sequence)
{
    if (!direct)
        return; // a probe is not passed on; a frame that was says nothing about a direct link
    const RadioSurveyTime when = _now();
    const uint16_t run = _runId;
    const uint32_t runLine = _runLine;
    _record([&](RadioSurveyMap &map)
            {
                uint8_t result = map.gatewayHeard(requesterSn, rssi, when, lineCode, run);
                result |= map.asked(requesterSn, sequence, run);
                // Only the modules of the line under test take part in its test
                if (run != 0 && runLine != 0 && map.learnLine(requesterSn, runLine))
                    result |= RADIO_SURVEY_CHANGED;
                return result; });
}

void RadioSurveyService::passedOn(uint32_t forwarderSn, uint32_t originSn, int8_t rssi, uint8_t lineCode)
{
    // A gateway is no radio module of a line, and every gateway uses the same serial
    if (!RadioSurveyMap::isModule(forwarderSn) || !RadioSurveyMap::isModule(originSn) || forwarderSn == originSn)
        return;
    const RadioSurveyTime when = _now();
    const uint16_t run = _runId;
    _record([&](RadioSurveyMap &map)
            {
                uint8_t result = map.heard(forwarderSn, originSn, when, run, RADIO_SURVEY_BY_FORWARD);
                result |= map.gatewayHeard(forwarderSn, rssi, when, lineCode, run);
                return result; });
}

void RadioSurveyService::supervisionSeries(uint32_t sn, bool direct, int8_t rssi, uint8_t lineCode)
{
    if (!direct)
        return; // the series is not passed on
    const RadioSurveyTime when = _now();
    _record([&](RadioSurveyMap &map)
            { return map.gatewayHeard(sn, rssi, when, lineCode, 0); });
}

void RadioSurveyService::moduleMissing(uint32_t reporterSn, uint32_t missingSn)
{
    const RadioSurveyTime when = _now();
    _record([&](RadioSurveyMap &map)
            { return map.reportedMissing(reporterSn, missingSn, when); });
}

void RadioSurveyService::modulePresent(uint32_t confirmingSn, uint32_t presentSn)
{
    const RadioSurveyTime when = _now();
    _record([&](RadioSurveyMap &map)
            { return map.heard(confirmingSn, presentSn, when, 0, RADIO_SURVEY_BY_PRESENT); });
}

void RadioSurveyService::probeResponse(uint32_t hearerSn, uint32_t requesterSn, bool direct, int8_t rssi, uint8_t lineCode)
{
    const RadioSurveyTime when = _now();
    const uint16_t run = _runId;
    const uint32_t runLine = _runLine;
    _record([&](RadioSurveyMap &map)
            {
                uint8_t result = map.heard(hearerSn, requesterSn, when, run);
                if (direct)
                    result |= map.gatewayHeard(hearerSn, rssi, when, lineCode, run);
                // The requester takes part in the test of the line under test. The hearer may be a
                // neighbour's module: its line stays what its own frames say.
                if (run != 0 && runLine != 0 && map.learnLine(requesterSn, runLine))
                    result |= RADIO_SURVEY_CHANGED;
                return result; });
}

void RadioSurveyService::signalProbeResponse(uint32_t sn, bool direct, int8_t rssi, uint32_t lineId, uint8_t lineCode,
                                             int8_t level)
{
    if (!direct)
        return;
    const RadioSurveyTime when = _now();
    const uint16_t run = _runId; // the Signal Probe of a discovery has a run of its own
    _record([&](RadioSurveyMap &map)
            {
                uint8_t result = map.gatewayHeard(sn, rssi, when, lineCode, run);
                if (map.learnLine(sn, lineId))
                    result |= RADIO_SURVEY_CHANGED;
                result |= map.heardGateway(sn, level, when);
                return result; });
}

void RadioSurveyService::learnLine(uint32_t sn, uint32_t lineId)
{
    // Called for most frames: without a survey there is nothing to look up
    if (_moduleCount.load() == 0 || !RadioSurveyMap::isModule(sn) || !RadioSurveyMap::isLine(lineId))
        return;
    _record([&](RadioSurveyMap &map)
            { return map.learnLine(sn, lineId) ? RADIO_SURVEY_CHANGED : (uint8_t)0; });
}

// ============================================================================
// REST
// ============================================================================

/* Why a discovery stopped. Compared by address: a reason given by _stopReason() is one of these. */
static const char *const WHY_CANCEL = "Ended by the user.";
static const char *const WHY_ALARM = "A smoke detector is alarming.";
static const char *const WHY_RADIO_OFF = "The radio was switched off.";
static const char *const WHY_RADIO = "The radio is not ready.";
static const char *const LINE_NOT_KNOWN = "Alarm line not known.";

static esp_err_t replyRefused(PsychicRequest *request, int code, const char *reason)
{
    JsonDocument doc;
    doc["success"] = false;
    doc["reason"] = reason;
    String body;
    serializeJson(doc, body);
    return request->reply(code, "application/json", body.c_str());
}

/* The names of the steps, in the order of the enums */
static const char *const STEPS[] = {"idle", "probe", "choose", "lines", "alarm-wait", "done",
                                    "cancelled", "failed", "alarm", "interrupted"};
static const char *const LINE_STEPS[] = {"waiting", "running", "done", "stopped", "failed", "alarm", "skipped"};

/// Index of `name` in `names`, -1 if it is none of them
static int stepIndex(const char *const *names, size_t count, const char *name)
{
    for (size_t i = 0; i < count; i++)
        if (strcmp(names[i], name) == 0)
            return (int)i;
    return -1;
}

void RadioSurveyService::_discoveryToJson(JsonObject root, bool live)
{
    const int64_t nowUs = esp_timer_get_time();
    const time_t now = time(nullptr);
    const bool clock = geniusTimeValid(now);

    xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
    const Discovery &d = _discovery;
    root["id"] = d.id;
    root["step"] = STEPS[(int)d.step];
    if (d.step != Step::Idle)
    {
        if (!d.reason.empty())
            root["reason"] = d.reason;
        root["withProbe"] = d.withProbe;
        if (d.startedAt != 0)
            root["startedAt"] = d.startedAt;
        if (live && _discoveryActive.load())
        {
            root["elapsedMs"] = (uint32_t)((nowUs - d.stepStartedUs) / 1000);
            root["stepMs"] = d.stepMs;
        }
        root["current"] = d.current;

        JsonArray responders = root["responders"].to<JsonArray>();
        for (const RadioSurveyResponder &responder : d.responders)
        {
            JsonObject entry = responders.add<JsonObject>();
            entry["sn"] = responder.sn;
            entry["line"] = responder.lineId;
            entry["code"] = responder.lineCode;
            entry["rssi"] = responder.rssi;
            if (responder.gwRssi != 0)
                entry["gwRssi"] = responder.gwRssi;
            entry["known"] = responder.known;
        }

        JsonArray lines = root["lines"].to<JsonArray>();
        for (const DiscoveryLine &line : d.lines)
        {
            JsonObject entry = lines.add<JsonObject>();
            entry["line"] = line.lineId;
            entry["code"] = line.lineCode;
            entry["registered"] = line.registered;
            entry["step"] = LINE_STEPS[(int)line.step];
            if (!line.reason.empty())
                entry["reason"] = line.reason;
            entry["started"] = line.started;
            entry["endSent"] = line.endSent;
            if (live && line.started && !line.endSent)
            {
                // How long the smoke detectors may still be in the test; -1: not known
                bool known = false;
                int64_t leftMs = 0;
                if (line.startedUs != 0)
                {
                    known = true;
                    leftMs = (int64_t)RADIO_SURVEY_LINE_TEST_MS - (nowUs - line.startedUs) / 1000;
                }
                else if (line.startedAt != 0 && clock)
                {
                    known = true;
                    leftMs = (int64_t)RADIO_SURVEY_LINE_TEST_MS - ((int64_t)now - (int64_t)line.startedAt) * 1000;
                }
                entry["testLeftMs"] = known ? (int32_t)(leftMs > 0 ? leftMs : 0) : -1;
            }
            if (line.startedAt != 0)
                entry["startedAt"] = line.startedAt;
            entry["modules"] = line.modules;
            entry["others"] = line.others;
            entry["links"] = line.links;
            if (!line.heard.empty())
            {
                JsonArray heard = entry["heard"].to<JsonArray>();
                for (uint32_t sn : line.heard)
                    heard.add(sn);
            }
        }
    }
    xSemaphoreGive(_discoveryMutex);
}

bool RadioSurveyService::_discoveryFromJson(JsonObject root)
{
    const int step = stepIndex(STEPS, sizeof(STEPS) / sizeof(STEPS[0]), root["step"] | "");
    if (step <= (int)Step::Idle)
        return false;

    Discovery d;
    d.id = root["id"] | 1;
    if (d.id == 0)
        d.id = 1;
    d.step = (Step)step;
    if (d.step == Step::Probe || d.step == Step::Choose || d.step == Step::Lines || d.step == Step::AlarmWait)
        d.step = Step::Interrupted; // only a result is kept, but a file may say otherwise
    d.reason = root["reason"] | "";
    d.withProbe = root["withProbe"] | false;
    d.startedAt = root["startedAt"] | 0u;
    d.current = root["current"] | -1;

    for (JsonObject entry : root["responders"].as<JsonArray>())
    {
        if (d.responders.size() >= RADIO_SURVEY_MAX_MODULES)
            break;
        RadioSurveyResponder responder;
        responder.sn = entry["sn"] | 0u;
        responder.lineId = entry["line"] | 0u;
        responder.lineCode = entry["code"] | 0;
        responder.rssi = (int8_t)(entry["rssi"] | 0);
        responder.gwRssi = (int8_t)(entry["gwRssi"] | 0);
        responder.known = entry["known"] | false;
        d.responders.push_back(responder);
    }
    for (JsonObject entry : root["lines"].as<JsonArray>())
    {
        if (d.lines.size() >= RADIO_SURVEY_MAX_DISCOVERY_LINES)
            break;
        DiscoveryLine line;
        line.lineId = entry["line"] | 0u;
        if (!RadioSurveyMap::isLine(line.lineId))
            continue;
        line.lineCode = entry["code"] | 0;
        line.registered = entry["registered"] | false;
        const int lineStep = stepIndex(LINE_STEPS, sizeof(LINE_STEPS) / sizeof(LINE_STEPS[0]), entry["step"] | "");
        line.step = lineStep < 0 || lineStep == (int)LineStep::Running ? LineStep::Failed : (LineStep)lineStep;
        line.reason = entry["reason"] | "";
        line.started = entry["started"] | false;
        line.endSent = entry["endSent"] | false;
        line.startedAt = entry["startedAt"] | 0u; // the time it has left is counted from this one now
        line.modules = entry["modules"] | 0;
        line.others = entry["others"] | 0;
        line.links = entry["links"] | 0;
        for (JsonVariant sn : entry["heard"].as<JsonArray>())
        {
            if (line.heard.size() >= RADIO_SURVEY_MAX_MODULES)
                break;
            line.heard.push_back(sn.as<uint32_t>());
        }
        d.lines.push_back(line);
    }
    if (d.current >= (int)d.lines.size())
        d.current = (int)d.lines.size() - 1;

    xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
    _discovery = d;
    xSemaphoreGive(_discoveryMutex);
    return true;
}

esp_err_t RadioSurveyService::_handleGet(PsychicRequest *request)
{
    PsychicJsonResponse response = PsychicJsonResponse(request, false);
    JsonObject root = response.getRoot();

    // Built from a copy: the packet handling does not wait for the JSON of a large survey
    std::unique_ptr<RadioSurveyMap> copy;
    read([&](RadioSurveyMap &map)
         { copy.reset(new RadioSurveyMap(map)); });
    copy->result.clear(); // the answer carries the discovery as it is now
    mapToJson(*copy, root);

    root["full"] = copy->leftOut; // something was not kept because a list is full
    JsonObject limits = root["limits"].to<JsonObject>();
    limits["modules"] = RADIO_SURVEY_MAX_MODULES;
    limits["links"] = RADIO_SURVEY_MAX_LINKS;
    _discoveryToJson(root["discovery"].to<JsonObject>());

    return response.send();
}

const char *RadioSurveyService::_startRefusal()
{
    if (_cc1101Ctrl->isRadioOff())
        return "Radio is switched off.";
    if (_cc1101Ctrl->getRadioState() != CC1101_RADIO_OK)
        return "Radio not ready.";
    if (_hooks.alarming && _hooks.alarming())
        return "A smoke detector is alarming.";
    if (_hooks.probeActive && _hooks.probeActive())
        return "A Signal Probe is running.";
    return nullptr;
}

bool RadioSurveyService::_surveyLineCode(uint32_t lineId, uint8_t &lineCode)
{
    bool found = false;
    read([&](RadioSurveyMap &map)
         {
             for (const RadioSurveyModule &module : map.modules)
             {
                 if (module.lineId == lineId && module.hasLineCode && genius_line_code_valid(module.lineCode))
                 {
                     lineCode = module.lineCode;
                     found = true;
                     break;
                 }
             } });
    return found;
}

const char *RadioSurveyService::_linesFromJson(JsonVariant lines, std::vector<DiscoveryLine> &out)
{
    if (!lines.is<JsonArray>())
        return "Alarm lines missing.";
    JsonArray list = lines.as<JsonArray>();
    if (list.size() > RADIO_SURVEY_MAX_DISCOVERY_LINES)
        return "Too many alarm lines.";

    for (JsonVariant entry : list)
    {
        if (!entry.is<uint32_t>() || !RadioSurveyMap::isLine(entry.as<uint32_t>()))
            return "Invalid alarm line.";
        const uint32_t lineId = entry.as<uint32_t>();
        bool twice = false;
        for (const DiscoveryLine &line : out)
            twice = twice || line.lineId == lineId;
        if (twice)
            continue;

        DiscoveryLine line;
        line.lineId = lineId;
        line.registered = _alarmLines->hasLine(lineId);
        if (line.registered)
            line.lineCode = _alarmLines->effectiveLineCode(lineId);
        else
        {
            // A line the gateway does not have: tested with the line setting its modules told
            bool found = false;
            xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
            for (const RadioSurveyResponder &responder : _discovery.responders)
            {
                if (responder.lineId == lineId && genius_line_code_valid(responder.lineCode))
                {
                    line.lineCode = responder.lineCode;
                    found = true;
                    break;
                }
            }
            xSemaphoreGive(_discoveryMutex);
            if (!found && !_surveyLineCode(lineId, line.lineCode))
                return LINE_NOT_KNOWN;
        }
        out.push_back(line);
    }
    return nullptr;
}

uint16_t RadioSurveyService::_nextRun()
{
    if (++_runCounter == 0)
        _runCounter = 1;
    return _runCounter;
}

esp_err_t RadioSurveyService::_handleStartDiscovery(PsychicRequest *request, JsonVariant &json)
{
    // {}: Signal Probe first. With alarm lines: their line tests without a Signal Probe, to test lines again.
    if (!json.is<JsonObject>())
        return replyRefused(request, 400, "Invalid JSON");
    // Asked first: its own Signal Probe would be named otherwise
    if (_discoveryActive.load())
        return replyRefused(request, 409, "A discovery is already running.");
    const char *refusal = _startRefusal();
    if (refusal != nullptr)
        return replyRefused(request, 409, refusal);

    const bool withProbe = json["lines"].isNull();
    std::vector<DiscoveryLine> lines;
    if (!withProbe)
    {
        const char *invalid = _linesFromJson(json["lines"], lines);
        if (invalid != nullptr)
            return replyRefused(request, invalid == LINE_NOT_KNOWN ? 404 : 400, invalid);
        if (lines.empty())
            return replyRefused(request, 400, "No alarm line chosen.");
    }

    const RadioSurveyTime when = _now();
    uint16_t id = 0;
    xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
    if (!_discoveryActive.load())
    {
        id = _discovery.id + 1;
        if (id == 0)
            id = 1;
        _discovery = Discovery();
        _discovery.id = id;
        _discovery.step = withProbe ? Step::Probe : Step::Lines;
        _discovery.withProbe = withProbe;
        _discovery.startedAt = when.now;
        _discovery.stepStartedUs = esp_timer_get_time();
        _discovery.stepMs = withProbe ? _hooks.probeMs : RADIO_SURVEY_RUN_MS;
        _discovery.lines = lines;
        _cancelRequested = false;
        _linesChosen = false;
        _discoveryActive = true;
    }
    xSemaphoreGive(_discoveryMutex);
    if (id == 0)
        return replyRefused(request, 409, "A discovery is already running.");

    _setOpenTest(0, 0, 0); // a test that was not ended before is not offered any more
    _keepResult();         // ... nor the result of the discovery before
    xTaskNotify(_taskHandle, NOTIFY_DISCOVERY, eSetBits);
    ESP_LOGI(TAG, "Discovery %u started (%s).", (unsigned)id, withProbe ? "Signal Probe first" : "line tests only");

    char body[48];
    snprintf(body, sizeof(body), "{\"success\":true,\"id\":%u}", (unsigned)id);
    return request->reply(202, "application/json", body);
}

esp_err_t RadioSurveyService::_handleChooseLines(PsychicRequest *request, JsonVariant &json)
{
    if (!json.is<JsonObject>())
        return replyRefused(request, 400, "Invalid JSON");
    std::vector<DiscoveryLine> lines;
    const char *invalid = _linesFromJson(json["lines"], lines);
    if (invalid != nullptr)
        return replyRefused(request, invalid == LINE_NOT_KNOWN ? 404 : 400, invalid);

    bool taken = false;
    xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
    if (_discovery.step == Step::Choose && !_linesChosen.load())
    {
        _discovery.lines = lines;
        _linesChosen = true;
        taken = true;
    }
    xSemaphoreGive(_discoveryMutex);
    if (!taken)
        return replyRefused(request, 409, "The discovery does not wait for a choice of alarm lines.");
    return request->reply(200, "application/json", "{\"success\":true}");
}

esp_err_t RadioSurveyService::_handleCancelDiscovery(PsychicRequest *request)
{
    // Nothing running: the caller has what it asked for
    if (_discoveryActive.load())
        _cancelRequested = true;
    return request->reply(200, "application/json", "{\"success\":true}");
}

esp_err_t RadioSurveyService::_handleEndTest(PsychicRequest *request, JsonVariant &json)
{
    if (!json.is<JsonObject>() || !json["lineId"].is<uint32_t>())
        return replyRefused(request, 400, "Alarm line missing.");
    const uint32_t lineId = json["lineId"].as<uint32_t>();

    if (_discoveryActive.load())
        return replyRefused(request, 409, "A discovery is running.");
    if (_hooks.alarming && _hooks.alarming())
        return replyRefused(request, 409, "A smoke detector is alarming.");
    if (_cc1101Ctrl->isRadioOff())
        return replyRefused(request, 409, "Radio is switched off.");
    if (_cc1101Ctrl->getRadioState() != CC1101_RADIO_OK)
        return replyRefused(request, 409, "Radio not ready.");

    bool found = false;
    uint8_t lineCode = 0;
    xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
    for (const DiscoveryLine &line : _discovery.lines)
    {
        if (line.lineId == lineId && line.started && !line.endSent)
        {
            lineCode = line.lineCode;
            found = true;
            break;
        }
    }
    xSemaphoreGive(_discoveryMutex);
    if (!found)
        return replyRefused(request, 404, "No line test of this alarm line to end.");

    const esp_err_t sent = _alarmLines->triggerLineTest(lineId, false, _alarmLines->hasLine(lineId) ? -1 : lineCode);
    if (sent == ESP_ERR_INVALID_STATE)
        return replyRefused(request, 409, "Radio busy transmitting.");
    if (sent == ESP_ERR_NOT_ALLOWED)
        return replyRefused(request, 409, "Radio is switched off.");
    if (sent != ESP_OK)
        return replyRefused(request, 500, "The end of the line test could not be sent.");

    xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
    for (DiscoveryLine &line : _discovery.lines)
        if (line.lineId == lineId)
            line.endSent = true;
    xSemaphoreGive(_discoveryMutex);
    update([&](RadioSurveyMap &map)
           {
               if (map.openTest.lineId != lineId)
                   return StateUpdateResult::UNCHANGED;
               map.openTest = RadioSurveyOpenTest();
               return StateUpdateResult::CHANGED; },
           RADIO_SURVEY_ORIGIN_OPEN_TEST);
    ESP_LOGI(TAG, "The line test of alarm line %lu was ended by request.", (unsigned long)lineId);
    _keepResult();
    _emitDiscovery();
    return request->reply(200, "application/json", "{\"success\":true}");
}

esp_err_t RadioSurveyService::_handleDismiss(PsychicRequest *request)
{
    if (_discoveryActive.load())
        return replyRefused(request, 409, "A discovery is running.");

    xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
    const uint16_t id = _discovery.id;
    _discovery = Discovery();
    _discovery.id = id;
    xSemaphoreGive(_discoveryMutex);
    _setOpenTest(0, 0, 0); // the user was told about a test that was not ended
    _keepResult();         // put away: it is not shown after a restart either
    _emitDiscovery();
    return request->reply(200, "application/json", "{\"success\":true}");
}

esp_err_t RadioSurveyService::_handlePositions(PsychicRequest *request, JsonVariant &json)
{
    if (!json.is<JsonObject>())
        return request->reply(400, "application/json", "{\"success\":false,\"reason\":\"Invalid JSON\"}");
    JsonObject body = json.as<JsonObject>();

    const bool reset = body["reset"] | false;
    JsonArray positions = body["positions"].as<JsonArray>();
    if (!positions.isNull() && positions.size() > RADIO_SURVEY_MAX_POSITIONS)
        return request->reply(400, "application/json", "{\"success\":false,\"reason\":\"Too many places.\"}");

    bool full = false;
    update([&](RadioSurveyMap &map)
           {
               bool changed = false;
               if (reset)
                   changed |= map.clearPositions();
               if (body["locked"].is<bool>() && map.locked != body["locked"].as<bool>())
               {
                   map.locked = body["locked"].as<bool>();
                   changed = true;
               }
               for (JsonObject entry : positions)
               {
                   if (!entry["sn"].is<uint32_t>() || !entry["x"].is<int>() || !entry["y"].is<int>())
                       continue;
                   const int x = constrain(entry["x"].as<int>(), INT16_MIN, INT16_MAX);
                   const int y = constrain(entry["y"].as<int>(), INT16_MIN, INT16_MAX);
                   const uint32_t sn = entry["sn"].as<uint32_t>();
                   const bool set = map.setPosition(sn, (int16_t)x, (int16_t)y);
                   changed |= set;
                   // A place that is there already and did not move needs no room
                   if (!set && !map.hasPosition(sn) && map.positions.size() >= RADIO_SURVEY_MAX_POSITIONS)
                       full = true;
               }
               return changed ? StateUpdateResult::CHANGED : StateUpdateResult::UNCHANGED; },
           RADIO_SURVEY_ORIGIN_REQUEST);

    if (full)
        return request->reply(507, "application/json", "{\"success\":false,\"reason\":\"No room for more places.\"}");
    return request->reply(200, "application/json", "{\"success\":true}");
}

esp_err_t RadioSurveyService::_handleClear(PsychicRequest *request)
{
    if (_discoveryActive.load())
        return replyRefused(request, 409, "A discovery is running.");

    update([&](RadioSurveyMap &map)
           {
               const bool changed = map.clearResults();
               _moduleCount = map.modules.size();
               return changed ? StateUpdateResult::CHANGED : StateUpdateResult::UNCHANGED; },
           RADIO_SURVEY_ORIGIN_REQUEST);
    ESP_LOGI(TAG, "Radio survey cleared.");
    xTaskNotify(_taskHandle, NOTIFY_CHANGED, eSetBits);
    return request->reply(200, "application/json", "{\"success\":true}");
}

esp_err_t RadioSurveyService::_handleForget(PsychicRequest *request, JsonVariant &json)
{
    if (!json.is<JsonObject>() || !json["sn"].is<uint32_t>())
        return request->reply(400, "application/json", "{\"success\":false,\"reason\":\"Serial number missing.\"}");
    const uint32_t sn = json["sn"].as<uint32_t>();

    bool changed = false;
    update([&](RadioSurveyMap &map)
           {
               changed = map.forget(sn);
               _moduleCount = map.modules.size();
               return changed ? StateUpdateResult::CHANGED : StateUpdateResult::UNCHANGED; },
           RADIO_SURVEY_ORIGIN_REQUEST);
    if (!changed)
        return request->reply(404, "application/json", "{\"success\":false,\"reason\":\"Radio module not in the survey.\"}");
    xTaskNotify(_taskHandle, NOTIFY_CHANGED, eSetBits);
    return request->reply(200, "application/json", "{\"success\":true}");
}

// ============================================================================
// Survey task: the discovery and the events for the web clients
// ============================================================================

void RadioSurveyService::_emit(const char *phase)
{
    JsonDocument doc;
    JsonObject root = doc.to<JsonObject>();
    root["phase"] = phase;
    _eventSocket->emitEvent(RADIO_SURVEY_EVENT, root);
}

void RadioSurveyService::_emitDiscovery()
{
    JsonDocument doc;
    JsonObject root = doc.to<JsonObject>();
    root["phase"] = "discovery";
    _discoveryToJson(root["discovery"].to<JsonObject>());
    _eventSocket->emitEvent(RADIO_SURVEY_EVENT, root);
}

void RadioSurveyService::_setStep(Step step, uint32_t stepMs, const char *reason)
{
    xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
    _discovery.step = step;
    _discovery.stepStartedUs = esp_timer_get_time();
    _discovery.stepMs = stepMs;
    if (reason != nullptr)
        _discovery.reason = reason;
    xSemaphoreGive(_discoveryMutex);
    _emitDiscovery();
}

void RadioSurveyService::_finish(Step step, const char *reason)
{
    _runId = 0;
    _runLine = 0;
    uint16_t id = 0;
    xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
    id = _discovery.id;
    _discovery.step = step;
    _discovery.reason = reason != nullptr ? reason : "";
    for (DiscoveryLine &line : _discovery.lines)
        if (line.step == LineStep::Waiting || line.step == LineStep::Running)
            line.step = LineStep::Skipped;
    _discoveryActive = false;
    _cancelRequested = false;
    xSemaphoreGive(_discoveryMutex);

    ESP_LOGI(TAG, "Discovery %u ended%s%s", (unsigned)id, reason != nullptr ? ": " : ".", reason != nullptr ? reason : "");
    _keepResult();
    _emitDiscovery();
    _emit("changed"); // the web clients read the survey again
}

void RadioSurveyService::_keepResult()
{
    // Running: nothing to keep yet, and what was kept of the one before is out of date
    std::string text;
    if (!_discoveryActive.load())
    {
        JsonDocument doc;
        _discoveryToJson(doc.to<JsonObject>(), false);
        if (strcmp(doc["step"] | "idle", "idle") != 0)
            serializeJson(doc, text);
    }
    update([&](RadioSurveyMap &map)
           {
               if (map.result == text)
                   return StateUpdateResult::UNCHANGED;
               map.result = text;
               return StateUpdateResult::CHANGED; },
           RADIO_SURVEY_ORIGIN_RESULT);
}

const char *RadioSurveyService::_stopReason()
{
    if (_cancelRequested.load())
        return WHY_CANCEL;
    if (_hooks.alarming && _hooks.alarming())
        return WHY_ALARM;
    if (_cc1101Ctrl->isRadioOff())
        return WHY_RADIO_OFF;
    if (_cc1101Ctrl->getRadioState() != CC1101_RADIO_OK)
        return WHY_RADIO;
    return nullptr;
}

bool RadioSurveyService::_wait(uint32_t ms, const char *&why)
{
    const int64_t until = esp_timer_get_time() + (int64_t)ms * 1000;
    while ((why = _stopReason()) == nullptr)
    {
        const int64_t left = until - esp_timer_get_time();
        if (left <= 0)
            return true;
        vTaskDelay(pdMS_TO_TICKS(left > 250000 ? 250 : (uint32_t)(left / 1000) + 1));
    }
    return false;
}

void RadioSurveyService::_setOpenTest(uint32_t lineId, uint8_t lineCode, uint32_t time)
{
    update([&](RadioSurveyMap &map)
           {
               if (map.openTest.lineId == lineId && map.openTest.lineCode == lineCode && map.openTest.time == time)
                   return StateUpdateResult::UNCHANGED;
               map.openTest.lineId = lineId;
               map.openTest.lineCode = lineCode;
               map.openTest.time = time;
               return StateUpdateResult::CHANGED; },
           RADIO_SURVEY_ORIGIN_OPEN_TEST);
}

bool RadioSurveyService::_sendEnd(uint32_t lineId, uint8_t lineCode, int attempts, bool waitForAir)
{
    bool sent = false;
    for (int attempt = 0; attempt < attempts && !sent; attempt++)
    {
        const esp_err_t result = _alarmLines->triggerLineTest(lineId, false, _alarmLines->hasLine(lineId) ? -1 : lineCode);
        if (result == ESP_OK)
            sent = true;
        else if (result == ESP_ERR_INVALID_STATE)
            vTaskDelay(pdMS_TO_TICKS(500)); // another transmission is on air
        else
            break; // radio switched off
    }
    if (sent && waitForAir)
    {
        // Until the frame that ends the test is out
        vTaskDelay(pdMS_TO_TICKS(500));
        for (int waited = 0; waited < 20 && _alarmLines->isTransmitting(); waited++)
            vTaskDelay(pdMS_TO_TICKS(250));
    }
    return sent;
}

void RadioSurveyService::_discover()
{
    auto ending = [](const char *why)
    { return why == WHY_CANCEL ? Step::Cancelled : why == WHY_ALARM ? Step::Alarm : Step::Failed; };
    const char *why = nullptr;

    xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
    const bool withProbe = _discovery.withProbe;
    const uint16_t id = _discovery.id;
    xSemaphoreGive(_discoveryMutex);

    if (withProbe)
    {
        // 1. The Signal Probe: which radio modules answer, of which alarm line
        const uint16_t probeRun = _nextRun();
        xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
        _discovery.probeRun = probeRun;
        xSemaphoreGive(_discoveryMutex);
        _runId = probeRun;
        const char *refused = _hooks.startProbe ? _hooks.startProbe() : "No Signal Probe available.";
        if (refused != nullptr)
        {
            _finish(Step::Failed, refused);
            return;
        }
        _setStep(Step::Probe, _hooks.probeMs);
        ESP_LOGI(TAG, "Discovery %u: Signal Probe started.", (unsigned)id);

        std::vector<RadioSurveyResponder> answers;
        bool probing = true;
        while (probing)
        {
            if (!_wait(1000, why))
            {
                _hooks.cancelProbe();
                _finish(ending(why), why);
                return;
            }
            answers.clear();
            probing = _hooks.probeAnswers(answers);
            xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
            _discovery.responders = answers;
            xSemaphoreGive(_discoveryMutex);
            _emitDiscovery();
        }
        _runId = 0;
        ESP_LOGI(TAG, "Discovery %u: %u radio modules answered the Signal Probe.", (unsigned)id, (unsigned)answers.size());

        // 2. The user chooses the alarm lines to test
        _setStep(Step::Choose, RADIO_SURVEY_CHOOSE_MS);
        const int64_t until = esp_timer_get_time() + (int64_t)RADIO_SURVEY_CHOOSE_MS * 1000;
        for (int ticks = 1; !_linesChosen.load() && esp_timer_get_time() < until; ticks++)
        {
            if (!_wait(1000, why))
            {
                _finish(ending(why), why);
                return;
            }
            if (ticks % 10 == 0)
                _emitDiscovery();
        }
        xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
        const bool chosen = _linesChosen.load();
        if (!chosen)
            _discovery.step = Step::Done; // a choice that comes now is refused
        const size_t chosenCount = _discovery.lines.size();
        xSemaphoreGive(_discoveryMutex);
        if (!chosen)
        {
            _finish(Step::Done, "No alarm lines were chosen in time.");
            return;
        }
        if (chosenCount == 0)
        {
            _finish(Step::Done);
            return;
        }
    }

    // 3. The line tests, one after the other
    xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
    const size_t count = _discovery.lines.size();
    xSemaphoreGive(_discoveryMutex);
    for (size_t i = 0; i < count; i++)
    {
        if (i > 0 && !_wait(RADIO_SURVEY_LINE_PAUSE_MS, why))
        {
            _finish(ending(why), why);
            return;
        }
        const Step result = _testLine(i, why);
        if (result != Step::Lines)
        {
            _finish(result, why);
            return;
        }
    }
    _finish(Step::Done);
}

RadioSurveyService::Step RadioSurveyService::_testLine(size_t index, const char *&why)
{
    auto ending = [](const char *reason)
    { return reason == WHY_CANCEL ? Step::Cancelled : reason == WHY_ALARM ? Step::Alarm : Step::Failed; };
    auto setLine = [&](const std::function<void(DiscoveryLine &)> &change)
    {
        xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
        change(_discovery.lines[index]);
        xSemaphoreGive(_discoveryMutex);
    };

    xSemaphoreTake(_discoveryMutex, portMAX_DELAY);
    const uint32_t lineId = _discovery.lines[index].lineId;
    const uint8_t lineCode = _discovery.lines[index].lineCode;
    const uint16_t probeRun = _discovery.probeRun;
    _discovery.current = (int)index;
    xSemaphoreGive(_discoveryMutex);

    // Start the test. The radio may be busy with another transmission for a moment.
    esp_err_t started = ESP_ERR_INVALID_STATE;
    for (int attempt = 0; attempt < 20; attempt++)
    {
        if ((why = _stopReason()) != nullptr)
            return ending(why); // not started: the line counts as skipped
        started = _alarmLines->triggerLineTest(lineId, true, _alarmLines->hasLine(lineId) ? -1 : lineCode);
        if (started != ESP_ERR_INVALID_STATE)
            break;
        vTaskDelay(pdMS_TO_TICKS(500));
    }
    if (started != ESP_OK)
    {
        const char *failure = started == ESP_ERR_NOT_ALLOWED     ? WHY_RADIO_OFF
                              : started == ESP_ERR_INVALID_STATE ? "The radio stayed busy with another transmission."
                              : started == ESP_ERR_NOT_FOUND     ? "The alarm line is not known any more."
                                                                 : "The line test could not be sent.";
        setLine([&](DiscoveryLine &line)
                {
                    line.step = LineStep::Failed;
                    line.reason = failure; });
        ESP_LOGW(TAG, "Line test of alarm line %lu not started: %s", (unsigned long)lineId, failure);
        _emitDiscovery();
        if (started == ESP_ERR_NOT_ALLOWED)
        {
            why = WHY_RADIO_OFF;
            return Step::Failed;
        }
        why = nullptr;
        return Step::Lines; // the other lines may still work
    }

    const uint16_t run = _nextRun();
    const RadioSurveyTime begun = _now();
    const int64_t startedUs = esp_timer_get_time();
    setLine([&](DiscoveryLine &line)
            {
                line.step = LineStep::Running;
                line.started = true;
                line.startedAt = begun.now;
                line.startedUs = startedUs;
                line.run = run; });
    _runLine = lineId;
    _runId = run;
    _setOpenTest(lineId, lineCode, begun.now);
    _setStep(Step::Lines, RADIO_SURVEY_RUN_MS);
    ESP_LOGI(TAG, "Line test of alarm line %lu started (listening for %d s).", (unsigned long)lineId, RADIO_SURVEY_RUN_MS / 1000);

    // Listen. The frame that starts the test is on air for the first three seconds.
    const int64_t until = startedUs + (int64_t)RADIO_SURVEY_RUN_MS * 1000;
    why = nullptr;
    while (esp_timer_get_time() < until)
    {
        const int64_t left = until - esp_timer_get_time();
        if (!_wait(left > 1000000 ? 1000 : (uint32_t)(left / 1000) + 1, why))
            break;
        uint16_t modules = 0, others = 0, links = 0;
        read([&](RadioSurveyMap &map)
             {
                 modules = map.lineModulesInRun(run, lineId);
                 others = map.modulesInRun(run) - modules;
                 links = map.linksInRun(run); });
        setLine([&](DiscoveryLine &line)
                {
                    line.modules = modules;
                    line.others = others;
                    line.links = links; });
        _emitDiscovery();
    }

    // End the test
    bool endSent = false;
    bool over = false; // the smoke detectors ended the test by themselves
    if (why == WHY_ALARM)
    {
        // Nothing is sent during an alarm. The end follows once the alarm is over, while the smoke
        // detectors may still be in the test.
        setLine([&](DiscoveryLine &line)
                { line.step = LineStep::Alarm; });
        const int64_t testEndUs = startedUs + (int64_t)RADIO_SURVEY_LINE_TEST_MS * 1000;
        _setStep(Step::AlarmWait, (uint32_t)((testEndUs - esp_timer_get_time()) / 1000), WHY_ALARM);
        ESP_LOGW(TAG, "Line test of alarm line %lu stopped by an alarm; it is ended after the alarm.", (unsigned long)lineId);
        // A radio that is not ready hears no end of the alarm and sends no end of the test: not waited for. (The
        // switch refuses to turn the radio off during an alarm; checked all the same.)
        auto radioStop = [&]() -> const char *
        { return _cc1101Ctrl->isRadioOff() ? WHY_RADIO_OFF : _cc1101Ctrl->getRadioState() != CC1101_RADIO_OK ? WHY_RADIO : nullptr; };
        for (int ticks = 1; _hooks.alarming() && !_cancelRequested.load() && esp_timer_get_time() < testEndUs && radioStop() == nullptr; ticks++)
        {
            vTaskDelay(pdMS_TO_TICKS(1000));
            if (ticks % 5 == 0)
                _emitDiscovery();
        }
        over = esp_timer_get_time() >= testEndUs;
        const char *radio = over ? nullptr : radioStop(); // a test that is over is left to the smoke detectors
        if (radio != nullptr)
            why = radio;
        if (radio == nullptr && !over && !_hooks.alarming() && !_cancelRequested.load())
            endSent = _sendEnd(lineId, lineCode, 30, true);
    }
    else if (why != WHY_RADIO_OFF && why != WHY_RADIO)
        endSent = _sendEnd(lineId, lineCode, 30, true); // as planned, or ended by the user: at once
    _runId = 0;
    _runLine = 0;
    if (endSent || over)
        _setOpenTest(0, 0, 0);
    else
        ESP_LOGW(TAG, "The line test of alarm line %lu could not be ended by the gateway.", (unsigned long)lineId);

    // What it heard. A test that ran its full time replaces what earlier tests said about the line.
    const bool regular = why == nullptr;
    std::vector<uint32_t> registered; // asked outside the lock of the survey: it takes the lock of the devices
    if (regular && _hooks.registered)
    {
        std::vector<uint32_t> ofLine;
        read([&](RadioSurveyMap &map)
             {
                 for (const RadioSurveyModule &module : map.modules)
                     if (module.lineId == lineId)
                         ofLine.push_back(module.sn); });
        for (uint32_t sn : ofLine)
            if (_hooks.registered(sn))
                registered.push_back(sn);
    }

    uint16_t modules = 0, others = 0, links = 0;
    std::vector<uint32_t> heard;
    auto collect = [&](RadioSurveyMap &map)
    {
        modules = map.lineModulesInRun(run, lineId);
        others = map.modulesInRun(run) - modules;
        links = map.linksInRun(run);
        for (const RadioSurveyModule &module : map.modules)
            if (module.run == run)
                heard.push_back(module.sn);
    };
    if (regular)
    {
        const RadioSurveyTime ended = _now();
        update([&](RadioSurveyMap &map)
               {
                   map.noteRun(lineId, ended.now, run);
                   collect(map);
                   map.replaceLine(lineId, run, probeRun, [&](uint32_t sn)
                                   { return std::find(registered.begin(), registered.end(), sn) != registered.end(); });
                   _moduleCount = map.modules.size();
                   return StateUpdateResult::CHANGED; },
               RADIO_SURVEY_ORIGIN_RUN);
    }
    else
        read(collect);

    const LineStep step = regular ? LineStep::Done
                          : why == WHY_CANCEL ? LineStep::Stopped
                          : why == WHY_ALARM  ? LineStep::Alarm
                                              : LineStep::Failed;
    setLine([&](DiscoveryLine &line)
            {
                line.step = step;
                line.reason = (regular || why == WHY_CANCEL || why == nullptr) ? "" : why;
                line.endSent = endSent;
                line.modules = modules;
                line.others = others;
                line.links = links;
                line.heard = heard; });
    ESP_LOGI(TAG, "Line test of alarm line %lu %s: %u radio modules of the line, %u of other installations, %u links.",
             (unsigned long)lineId, regular ? "done" : "ended early", (unsigned)modules, (unsigned)others, (unsigned)links);
    _emitDiscovery();
    _emit("changed"); // the web clients read the survey again

    return regular ? Step::Lines : ending(why);
}

void RadioSurveyService::_task()
{
    while (1)
    {
        uint32_t requested = 0;
        xTaskNotifyWait(0, UINT32_MAX, &requested, portMAX_DELAY);

        if (requested & NOTIFY_DISCOVERY)
        {
            _discover(); // its last events have the web clients read the survey again
            ESP_LOGD(TAG, "Stack of the survey task: %u bytes never used.", (unsigned)uxTaskGetStackHighWaterMark(nullptr));
        }

        if (requested & NOTIFY_CHANGED)
        {
            // Changes come in bursts: one event for all of them
            vTaskDelay(pdMS_TO_TICKS(RADIO_SURVEY_CHANGE_EVENT_DELAY_MS));
            ulTaskNotifyValueClear(nullptr, NOTIFY_CHANGED);
            if (!_discoveryActive.load())
                _emit("changed");
        }
    }
}
