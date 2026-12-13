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

RadioSurveyService::RadioSurveyService(ESP32SvelteKit *sveltekit, AlarmLinesService *alarmLines, CC1101Controller *cc1101Ctrl)
    : _server(sveltekit->getServer()),
      _securityManager(sveltekit->getSecurityManager()),
      _eventSocket(sveltekit->getSocket()),
      _alarmLines(alarmLines),
      _cc1101Ctrl(cc1101Ctrl),
      _fsPersistence(RadioSurveyService::mapToJson, RadioSurveyService::mapFromJson, this, sveltekit->getFS(), RADIO_SURVEY_FILE)
{
}

void RadioSurveyService::begin()
{
    // Its event is registered by the gateway, before the services that read large files
    _fsPersistence.readFromFS();
    read([this](RadioSurveyMap &map)
         { _moduleCount = map.modules.size(); });

    /* Nobody waits for this file: what a radio packet adds must not hold up the packet handling,
     * and a module moved on the map is sent place by place. The writer task writes it. */
    _fsPersistence.setWriteModeResolver([](const String &)
                                        { return FSWriteMode::DEFERRED; },
                                        RADIO_SURVEY_PERSISTENCE_MAX_DELAY_MS);

    xTaskCreatePinnedToCore(_taskImpl, "radio-survey", RADIO_SURVEY_TASK_STACK, this, 5, &_taskHandle, ESP32SVELTEKIT_RUNNING_CORE);

    _server->on(RADIO_SURVEY_PATH, HTTP_GET,
                _securityManager->wrapRequest(std::bind(&RadioSurveyService::_handleGet, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_AUTHENTICATED));
    _server->on(RADIO_SURVEY_PATH_RUN, HTTP_POST,
                _securityManager->wrapCallback(std::bind(&RadioSurveyService::_handleStartRun, this, std::placeholders::_1, std::placeholders::_2),
                                               AuthenticationPredicates::IS_ADMIN));
    _server->on(RADIO_SURVEY_PATH_RUN_STOP, HTTP_POST,
                _securityManager->wrapRequest(std::bind(&RadioSurveyService::_handleStopRun, this, std::placeholders::_1),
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
    _record([&](RadioSurveyMap &map)
            {
                uint8_t result = map.gatewayHeard(requesterSn, rssi, when, lineCode, run);
                result |= map.asked(requesterSn, sequence, run);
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
    _record([&](RadioSurveyMap &map)
            {
                uint8_t result = map.heard(hearerSn, requesterSn, when, run);
                if (direct)
                    result |= map.gatewayHeard(hearerSn, rssi, when, lineCode, run);
                return result; });
}

void RadioSurveyService::signalProbeResponse(uint32_t sn, bool direct, int8_t rssi, uint32_t lineId, uint8_t lineCode)
{
    if (!direct)
        return;
    const RadioSurveyTime when = _now();
    _record([&](RadioSurveyMap &map)
            {
                uint8_t result = map.gatewayHeard(sn, rssi, when, lineCode, 0);
                if (map.learnLine(sn, lineId))
                    result |= RADIO_SURVEY_CHANGED;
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

void RadioSurveyService::_runToJson(JsonObject run)
{
    const bool active = _runActive.load();
    run["active"] = active;
    if (!active)
        return;

    const uint16_t id = _runCounter;
    run["lineId"] = _runLineId;
    run["elapsedMs"] = (uint32_t)((esp_timer_get_time() - _runStartedUs) / 1000);
    run["durationMs"] = RADIO_SURVEY_RUN_MS;
    read([&](RadioSurveyMap &map)
         {
             run["modules"] = map.modulesInRun(id);
             run["links"] = map.linksInRun(id); });
}

esp_err_t RadioSurveyService::_handleGet(PsychicRequest *request)
{
    PsychicJsonResponse response = PsychicJsonResponse(request, false);
    JsonObject root = response.getRoot();

    // Built from a copy: the packet handling does not wait for the JSON of a large survey
    std::unique_ptr<RadioSurveyMap> copy;
    read([&](RadioSurveyMap &map)
         { copy.reset(new RadioSurveyMap(map)); });
    mapToJson(*copy, root);

    root["full"] = copy->leftOut; // something was not kept because a list is full
    JsonObject limits = root["limits"].to<JsonObject>();
    limits["modules"] = RADIO_SURVEY_MAX_MODULES;
    limits["links"] = RADIO_SURVEY_MAX_LINKS;
    _runToJson(root["run"].to<JsonObject>());

    return response.send();
}

esp_err_t RadioSurveyService::_handleStartRun(PsychicRequest *request, JsonVariant &json)
{
    if (!json.is<JsonObject>() || !json["lineId"].is<uint32_t>())
        return request->reply(400, "application/json", "{\"success\":false,\"reason\":\"Alarm line missing.\"}");
    const uint32_t lineId = json["lineId"].as<uint32_t>();

    if (_cc1101Ctrl->isRadioOff())
        return request->reply(409, "application/json", "{\"success\":false,\"reason\":\"Radio is switched off.\"}");
    if (_cc1101Ctrl->getRadioState() != CC1101_RADIO_OK)
        return request->reply(409, "application/json", "{\"success\":false,\"reason\":\"Radio not ready.\"}");

    if (_runGuard)
    {
        const char *reason = _runGuard();
        if (reason != nullptr)
        {
            JsonDocument doc;
            doc["success"] = false;
            doc["reason"] = reason;
            String body;
            serializeJson(doc, body);
            return request->reply(409, "application/json", body.c_str());
        }
    }

    bool expected = false;
    if (!_runActive.compare_exchange_strong(expected, true))
        return request->reply(409, "application/json", "{\"success\":false,\"reason\":\"A line test of the radio survey is already running.\"}");

    const esp_err_t started = _alarmLines->triggerLineTest(lineId, true);
    if (started != ESP_OK)
    {
        _runActive = false;
        if (started == ESP_ERR_NOT_FOUND)
            return request->reply(404, "application/json", "{\"success\":false,\"reason\":\"Alarm line not known.\"}");
        if (started == ESP_ERR_INVALID_STATE)
            return request->reply(409, "application/json", "{\"success\":false,\"reason\":\"Radio busy transmitting.\"}");
        if (started == ESP_ERR_NOT_ALLOWED)
            return request->reply(409, "application/json", "{\"success\":false,\"reason\":\"Radio is switched off.\"}");
        return request->reply(500, "application/json", "{\"success\":false,\"reason\":\"The line test could not be started.\"}");
    }

    if (++_runCounter == 0)
        _runCounter = 1;
    _runLineId = lineId;
    _runStartedUs = esp_timer_get_time();
    _runStop = false;
    _runId = _runCounter;
    xTaskNotify(_taskHandle, NOTIFY_RUN, eSetBits);

    ESP_LOGI(TAG, "Guided line test of alarm line %lu started (listening for %d s).", (unsigned long)lineId,
             RADIO_SURVEY_RUN_MS / 1000);

    char body[96];
    snprintf(body, sizeof(body), "{\"success\":true,\"lineId\":%lu,\"durationMs\":%d}", (unsigned long)lineId, RADIO_SURVEY_RUN_MS);
    return request->reply(202, "application/json", body);
}

esp_err_t RadioSurveyService::_handleStopRun(PsychicRequest *request)
{
    // Nothing running: the caller has what it asked for
    if (_runActive.load())
        _runStop = true;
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
                   const size_t before = map.positions.size();
                   const bool set = map.setPosition(entry["sn"].as<uint32_t>(), (int16_t)x, (int16_t)y);
                   changed |= set;
                   if (!set && before >= RADIO_SURVEY_MAX_POSITIONS)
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
    if (_runActive.load())
        return request->reply(409, "application/json", "{\"success\":false,\"reason\":\"A line test of the radio survey is running.\"}");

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
// Survey task: the guided line test and the events for the web clients
// ============================================================================

void RadioSurveyService::_emit(const char *phase, bool withRun, bool stopSent)
{
    JsonDocument doc;
    JsonObject root = doc.to<JsonObject>();
    root["phase"] = phase;
    if (withRun)
    {
        const uint16_t id = _runCounter;
        root["lineId"] = _runLineId;
        root["elapsedMs"] = (uint32_t)((esp_timer_get_time() - _runStartedUs) / 1000);
        root["durationMs"] = RADIO_SURVEY_RUN_MS;
        read([&](RadioSurveyMap &map)
             {
                 root["modules"] = map.modulesInRun(id);
                 root["links"] = map.linksInRun(id); });
        if (strcmp(phase, "done") == 0)
            root["stopSent"] = stopSent; // false: the test was not ended by the gateway
    }
    _eventSocket->emitEvent(RADIO_SURVEY_EVENT, root);
}

void RadioSurveyService::_run()
{
    // Listen. The frame that starts the test is on air for the first three seconds.
    _emit("running", true);
    while (!_runStop.load() && (esp_timer_get_time() - _runStartedUs) < (int64_t)RADIO_SURVEY_RUN_MS * 1000)
    {
        vTaskDelay(pdMS_TO_TICKS(1000));
        _emit("running", true);
    }
    const bool stoppedEarly = _runStop.load();

    // End the test. The radio may be busy with another transmission for a moment.
    bool stopSent = false;
    for (int attempt = 0; attempt < 30 && !stopSent; attempt++)
    {
        const esp_err_t stopped = _alarmLines->triggerLineTest(_runLineId, false);
        if (stopped == ESP_OK)
            stopSent = true;
        else if (stopped == ESP_ERR_INVALID_STATE)
            vTaskDelay(pdMS_TO_TICKS(500));
        else
            break; // radio switched off, alarm line removed meanwhile
    }
    if (stopSent)
    {
        // Until the frame that ends the test is out
        vTaskDelay(pdMS_TO_TICKS(500));
        for (int waited = 0; waited < 20 && _alarmLines->isTransmitting(); waited++)
            vTaskDelay(pdMS_TO_TICKS(250));
    }
    else
        ESP_LOGW(TAG, "The line test of alarm line %lu could not be ended by the gateway.", (unsigned long)_runLineId);

    const uint16_t id = _runCounter;
    const RadioSurveyTime when = _now();
    uint16_t modules = 0, links = 0;
    update([&](RadioSurveyMap &map)
           {
               map.noteRun(_runLineId, when.now, id);
               modules = map.modulesInRun(id);
               links = map.linksInRun(id);
               return StateUpdateResult::CHANGED; },
           RADIO_SURVEY_ORIGIN_RUN);
    ESP_LOGI(TAG, "Guided line test of alarm line %lu %s: %u radio modules, %u links.", (unsigned long)_runLineId,
             stoppedEarly ? "ended early" : "done", (unsigned)modules, (unsigned)links);

    _runId = 0;
    _runActive = false;
    _emit("done", true, stopSent);
    ESP_LOGD(TAG, "Stack of the survey task: %u bytes never used.", (unsigned)uxTaskGetStackHighWaterMark(nullptr));
}

void RadioSurveyService::_task()
{
    while (1)
    {
        uint32_t requested = 0;
        xTaskNotifyWait(0, UINT32_MAX, &requested, portMAX_DELAY);

        if (requested & NOTIFY_RUN)
            _run(); // its last event has the web clients read the survey again

        if (requested & NOTIFY_CHANGED)
        {
            // Changes come in bursts: one event for all of them
            vTaskDelay(pdMS_TO_TICKS(RADIO_SURVEY_CHANGE_EVENT_DELAY_MS));
            ulTaskNotifyValueClear(nullptr, NOTIFY_CHANGED);
            if (!_runActive.load())
                _emit("changed", false);
        }
    }
}
