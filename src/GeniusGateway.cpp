/**
 * @file GeniusGateway.cpp
 * @brief Implementation of the main gateway service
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

#include <GeniusGateway.h>
#include <GatewaySettingsService.h>
#include <IPUtils.h>
#include <Utils.hpp>

TaskHandle_t GeniusGateway::xRxTaskHandle = nullptr;
TaskHandle_t GeniusGateway::xHandleTaskHandle = nullptr;

static void nofifyReceivedPacket() // !!! This function is called from ISR !!!
{
    BaseType_t xHigherPriorityTaskWoken = pdFALSE;

    // Notify the waiting (blocked) RX task that a packet is ready to be read from RX FIFO
    vTaskNotifyGiveIndexedFromISR(GeniusGateway::xRxTaskHandle,
                                  RX_TASK_NOTIFICATION_INDEX,
                                  &xHigherPriorityTaskWoken);

    /* If xHigherPriorityTaskWoken is now set to pdTRUE then a context switch should be
       performed to ensure the interrupt returns directly to the highest priority task. */
    portYIELD_FROM_ISR(xHigherPriorityTaskWoken);
}

GeniusGateway::GeniusGateway(ESP32SvelteKit *sveltekit) : _server(sveltekit->getServer()),
                                                          _securityManager(sveltekit->getSecurityManager()),
                                                          _mqttClient(sveltekit->getMqttClient()),
                                                          _sveltekit(sveltekit),
                                                          _alarmPublishingSettingsService(sveltekit),
                                                          _reportSettingsService(sveltekit),
                                                          _gatewaySettings(sveltekit),
                                                          _gatewayDeviceMqttService(sveltekit->getHAService(), &_gatewaySettings),
                                                          _geniusDevices(sveltekit, _mqttClient, &_alarmPublishingSettingsService),
                                                          _alarmLines(sveltekit, _mqttClient, &this->_cc1101Controller, &_alarmPublishingSettingsService),
                                                          _wsLogger(sveltekit),
                                                          _visualizerSettingsService(sveltekit),
                                                          _cc1101Controller(sveltekit),
                                                          _cc1101PinsService(sveltekit),
                                                          _alarmBlocker(sveltekit),
                                                          _radioSurvey(sveltekit, &_alarmLines, &_cc1101Controller),
                                                          _eventSocket(sveltekit->getSocket()),
                                                          _lastPacketHash(0),
                                                          _hasLastPacketHash(false)
{
}

void GeniusGateway::begin()
{
    /* Receiving and handling are two tasks. The reception task reads the radio chip, drops the
     * repetitions and hands every new packet over through this queue - it never waits for a lock,
     * for MQTT or for a web client. The queue is put into PSRAM by name (FreeRTOS would take it
     * from the internal RAM); without PSRAM it stays small. */
    _handleQueue = psramFound()
                       ? xQueueCreateWithCaps(HANDLE_QUEUE_LENGTH, sizeof(cc1101_packet_t), MALLOC_CAP_SPIRAM)
                       : xQueueCreate(HANDLE_QUEUE_LENGTH_NO_PSRAM, sizeof(cc1101_packet_t));
    if (_handleQueue == nullptr ||
        xTaskCreatePinnedToCoreWithCaps(this->_handle_packetsImpl, HANDLE_TASK_NAME, HANDLE_TASK_STACK_SIZE, this,
                                        HANDLE_TASK_PRIORITY, &GeniusGateway::xHandleTaskHandle, RX_TASK_CORE_AFFINITY,
                                        MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT) != pdPASS)
        ESP_LOGE(TAG, "No queue or no task to handle the radio packets - they are received but not handled.");

    /* Create packet reception task - stack forced to internal DRAM so ISR-driven
     * task notifications and real-time CC1101 reads are not slowed by PSRAM latency.
     * CONFIG_SPIRAM_MALLOC_ALWAYSINTERNAL=128 would otherwise route this stack to PSRAM. */
    BaseType_t xReturned;
    xReturned = xTaskCreatePinnedToCoreWithCaps(
        this->_rx_packetsImpl,
        RX_TASK_NAME,
        RX_TASK_STACK_SIZE,
        this,
        RX_TASK_PRIORITY,
        &GeniusGateway::xRxTaskHandle,
        RX_TASK_CORE_AFFINITY,
        MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);

    if (xReturned == pdPASS)
    {
        ESP_LOGI(TAG, "RX task created (%p).", GeniusGateway::xRxTaskHandle);
        // Radio bring-up happens below, from the persisted pin configuration, once the
        // CC1101PinsService has loaded (see _cc1101Controller.bringUp()).
    }
    else
    {
        ESP_LOGE(TAG, "RX task creation failed.");
    }

    /* Register events and start fast services BEFORE the slow FS-loading services below.
     * A WebSocket client that auto-reconnects right after MQTT connects can subscribe
     * before 50-device JSON loading completes; pre-registering here prevents the
     * "unregistered event" warnings for rem-alarm-block-time / alarm / cc1101_status. */
    _cc1101Controller.begin();
    _alarmBlocker.begin();
    /* A blocked alarm that still lasts when the blocking time is over is raised then (the detector
     * announced its alarm start only once). Runs in the loop task or the HTTP task, not in the RX task. */
    _alarmBlocker.onBlockingEnded([this](const std::vector<uint32_t> &stillAlarming)
                                  {
                                      for (uint32_t detectorSN : stillAlarming)
                                      {
                                          if (_geniusDevices.setAlarm(detectorSN))
                                              _geniusDevices.mqttPublishDeviceState(detectorSN);
                                      }
                                      _requestAlarmStateEmit(); });
    _eventSocket->registerEvent(GATEWAY_EVENT_ALARM);
    _eventSocket->registerEvent(GATEWAY_EVENT_DEVICE_STATUS);
    _eventSocket->registerEvent(GATEWAY_EVENT_CONFIG_CHECK_PROBE);
    // For administrators, like the survey itself (GET /rest/radio-survey)
    _eventSocket->registerEvent(RADIO_SURVEY_EVENT, AuthenticationPredicates::IS_ADMIN);

    /* ConfigCheckProbe survey: mutex guarding the session state. The response window and
     * finalize run on the dedicated worker task created below. */
    _probeMutex = xSemaphoreCreateMutex();

    /* Initialize Alarm Publishing Settings Service first - other services depend on its settings */
    _alarmPublishingSettingsService.begin();
    /* Initialize Report Settings Service */
    _reportSettingsService.begin();
    /* Initialize Gateway Settings Service - must be before Gateway Device MQTT Service */
    _gatewaySettings.begin();
    /* Initialize Gateway Device MQTT Service. Its "Radio" sensor follows the radio controller. */
    _gatewayDeviceMqttService.setRadioStateSource([this]() -> const char *
                                                  {
                                                      if (_cc1101Controller.isRadioOff())
                                                          return GatewayDeviceMqttService::RADIO_OFF;
                                                      return _cc1101Controller.getRadioState() == CC1101_RADIO_OK
                                                                 ? GatewayDeviceMqttService::RADIO_LISTENING
                                                                 : GatewayDeviceMqttService::RADIO_NOT_READY;
                                                  });
    _gatewayDeviceMqttService.begin();
    _cc1101Controller.onRadioChange([this]()
                                    { _gatewayDeviceMqttService.publishRadioState(); });
    /* The radio is not switched off while a smoke detector is alarming: the end of the alarm
     * would not be heard, and it would stay in the gateway and in Home Assistant. */
    _cc1101Controller.setRadioOffGuard([this]() -> const char *
                                       { return _geniusDevices.isAlarming() ? "A smoke detector is alarming." : nullptr; });
    /* Initialize Gateway Devices Service */
    _geniusDevices.begin();
    /* Tell the front end whenever a smoke detector's status changes - received over the air or
     * reset manually. Both paths update the devices with the DEVICE_STATUS_CHANGE origin. The
     * event is sent by the event task: the handler runs in the packet reception task. */
    _geniusDevices.addUpdateHandler([this](const String &originId)
                                    {
                                        if (originId == DEVICE_STATUS_CHANGE)
                                            _requestDeviceStatusEmit(); },
                                    false);
    /* Initialize Alarm Lines Service. The automatic line setting of a line comes from its smoke
     * detectors; the list of lines that still lack one follows every change of the detectors. */
    _alarmLines.setLineCodeResolver([this](uint32_t lineId, uint8_t &code)
                                    {
                                        bool mixed;
                                        return _geniusDevices.lineCodeOfLine(lineId, code, mixed); });
    _alarmLines.begin();
    _alarmLines.refreshLineCodeCache();
    // An adopted line gets its Home Assistant entities from the task that publishes what was added.
    // No adoption while a discovery of the radio survey runs: both wait for line tests.
    _alarmLines.setAdoptedHook([this]()
                               { _requestHaPublishOfAdded(); });
    _alarmLines.setAdoptionRefusal([this]() -> const char *
                                   { return _radioSurvey.isRunning() ? "A discovery is running." : nullptr; });
    /* Smoke detectors and alarm lines that were removed while the broker was not reachable are
     * still in Home Assistant. With both lists read, the gateway looks for what the broker retains
     * for sub-devices it does not have and clears it - now, should MQTT be connected already, and
     * after every connect. Each list answers for its own kind; any other name is left alone. */
    _sveltekit->getHAService()->enableLeftoverSweep("genius-", [this](const String &id)
                                                    {
                                                        static const char *LINE = "genius-alarmline-";
                                                        const bool line = id.startsWith(LINE);
                                                        const String number = id.substring(line ? strlen(LINE) : strlen("genius-"));
                                                        if (number.isEmpty())
                                                            return false;
                                                        for (char c : number)
                                                            if (c < '0' || c > '9')
                                                                return false;
                                                        return line ? _alarmLines.haLeftoversMayBeCleared()
                                                                    : _geniusDevices.haLeftoversMayBeCleared(); });
    _sveltekit->getHAService()->requestLeftoverSweep();
    _geniusDevices.addUpdateHandler([this](const String &originId)
                                    { _alarmLines.refreshLineCodeCache(); },
                                    false);
    /* MQTT value tree: its per-line topics carry the names of the alarm lines */
    _geniusDevices.setLineNameProvider([this]()
                                       {
                                           std::vector<genius_tree::LineName> names;
                                           for (const auto &line : _alarmLines.getLineNames())
                                               names.push_back({line.first, line.second});
                                           return names; });
    _alarmLines.addUpdateHandler([this](const String &originId)
                                 { _geniusDevices.treeMarkDirty(); },
                                 false);
    /* Radio survey. Its discovery starts with the Signal Probe of the gateway; its line tests make the
     * smoke detectors of a line sound: not while one of them is alarming. */
    RadioSurveyHooks surveyHooks;
    surveyHooks.probeMs = CONFIG_CHECK_PROBE_SWEEPS * CONFIG_CHECK_PROBE_COLLECT_MS; // the first sweep is on air while it listens
    surveyHooks.startProbe = [this]()
    { return _startProbe(); };
    surveyHooks.cancelProbe = [this]()
    { _cancelProbe(); };
    surveyHooks.probeActive = [this]()
    { return (bool)_probeActive; };
    surveyHooks.probeAnswers = [this](std::vector<RadioSurveyResponder> &answers)
    {
        std::vector<config_check_responder_t> responders;
        xSemaphoreTake(_probeMutex, portMAX_DELAY);
        const bool active = _probeActive;
        responders = _probeResponders;
        xSemaphoreGive(_probeMutex);
        for (const auto &r : responders)
        {
            RadioSurveyResponder answer;
            answer.sn = r.radioModuleSN;
            answer.lineId = r.lineId;
            answer.lineCode = r.lineCode; // what a line test of its line has to be sent with
            answer.rssi = r.rssi;
            answer.gwRssi = r.gwRssi;
            answer.known = _geniusDevices.isRadioModuleKnown(r.radioModuleSN);
            answers.push_back(answer);
        }
        return active;
    };
    surveyHooks.alarming = [this]()
    { return _geniusDevices.isAlarming(); };
    surveyHooks.registered = [this](uint32_t sn)
    { return _geniusDevices.isRadioModuleKnown(sn); };
    _radioSurvey.setHooks(surveyHooks);
    _radioSurvey.begin();
    // First start with the adoption: the radio survey holds radio modules of lines that were heard
    // before the gateway listed every line it hears. They are listed now, as lines that were heard -
    // the map shows the smoke detectors of a line in the colour the list gives it.
    if (_alarmLines.takenOverNow())
    {
        std::vector<std::pair<uint32_t, int>> heard;
        _radioSurvey.read([&](RadioSurveyMap &map)
                          {
                              for (const RadioSurveyModule &module : map.modules)
                                  if (module.lineId != 0)
                                      heard.emplace_back(module.lineId, module.hasLineCode ? (int)module.lineCode : -1); });
        for (const auto &line : heard)
            _alarmLines.noteLineHeard(line.first, line.second);
    }
    /* Initialize WS Logger */
    _wsLogger.begin();
    /* Initialize Packet Vizualizer Settings */
    _visualizerSettingsService.begin();
    /* Initialize CC1101 runtime pin configuration service */
    _cc1101PinsService.begin();

    /* Bring up the radio from the persisted pin configuration (must follow _cc1101PinsService.begin()).
     * Stays UNCONFIGURED if no valid pins are set; RX monitoring is enabled only on success. */
    /* The task that handles the radio packets has no time to write to flash: a device list of
     * 40 KB takes a second, and the packets that come meanwhile wait behind it. (Up to v1.6.2
     * the task that receives the packets handled and wrote itself - every copy of a frame that
     * arrived meanwhile was lost.) What that task changes in the
     * device list or the alarm lines is only marked; the writer task writes it, at the latest
     * GATEWAY_PERSISTENCE_MAX_DELAY_MS after the first unsaved change. The start and the end of an
     * alarm - and a detector registered from its alarm - are written at once: a restart right after
     * must not make the gateway forget an alarm that still lasts. Every other task (a change made
     * in the web interface, an import) writes as before, and answers when it is on flash. */
    _geniusDevices.setPersistenceWriteMode(
        [](const String &originId)
        {
            if (xTaskGetCurrentTaskHandle() != GeniusGateway::xHandleTaskHandle)
                return FSWriteMode::NOW;
            return (originId == ALARM_STATE_CHANGE || originId == GENIUS_DEVICE_ADDED_FROM_PACKET)
                       ? FSWriteMode::DEFERRED_AT_ONCE
                       : FSWriteMode::DEFERRED;
        },
        GATEWAY_PERSISTENCE_MAX_DELAY_MS);
    _alarmLines.setPersistenceWriteMode(
        [](const String &originId)
        {
            return xTaskGetCurrentTaskHandle() == GeniusGateway::xHandleTaskHandle ? FSWriteMode::DEFERRED
                                                                                     : FSWriteMode::NOW;
        },
        GATEWAY_PERSISTENCE_MAX_DELAY_MS);

    if (GeniusGateway::xRxTaskHandle != nullptr)
    {
        _cc1101Controller.bringUp(&_cc1101PinsService, nofifyReceivedPacket);
        // Re-initialize the radio live whenever the pin configuration changes (no reboot).
        _cc1101PinsService.addUpdateHandler([this](const String & /*originId*/)
                                            { _cc1101Controller.reconfigure(); },
                                            false);
    }
    else
        ESP_LOGE(TAG, "Skipping CC1101 bring-up: RX task not available.");

    /* Perform a full publish (all devices and states), if MQTT client connects.
     * The actual work runs in a persistent task (_mqttPublishTask) that blocks on
     * a task notification. onConnect simply wakes it - the MQTT event task is
     * freed immediately, which is required for synchronous (async=false) publishes
     * to work without deadlocking. */
    _mqttClient->onConnect([this](bool /*sessionPresent*/)
                           {
                               xTaskNotify(_mqttPublishTaskHandle, MQTT_PUBLISH_NOTIFY_CONNECT, eSetBits);
                           });

    xTaskCreatePinnedToCore(
        _mqttPublishTaskImpl,
        "mqtt-ha-publish",
        6144,
        this,
        5,
        &_mqttPublishTaskHandle,
        ESP32SVELTEKIT_RUNNING_CORE);

    /* ConfigCheckProbe finalize worker: runs the survey close-out (device RSSI updates, one flash
     * write, WS emit) on a task that may block - not the HTTP handler thread that starts the probe. */
    xTaskCreatePinnedToCore(
        _probeFinalizeTaskImpl,
        "ccprobe-final",
        4096,
        this,
        5,
        &_probeFinalizeTaskHandle,
        ESP32SVELTEKIT_RUNNING_CORE);

    /* Alarm event worker: sends the alarm state to the web clients, so the packet reception
     * task never waits for a browser. */
    xTaskCreatePinnedToCore(
        _alarmEventTaskImpl,
        "alarm-event",
        4096,
        this,
        5,
        &_alarmEventTaskHandle,
        ESP32SVELTEKIT_RUNNING_CORE);

    /* Register endpoint to end all alarms and block new alarms for a specified amount of time */
    _server->on(GATEWAY_SERVICE_PATH_END_ALARMS,
                HTTP_POST,
                _securityManager->wrapCallback(std::bind(&GeniusGateway::_handleEndAlarming, this, std::placeholders::_1, std::placeholders::_2),
                                               AuthenticationPredicates::IS_ADMIN));

    /* Register endpoint to end alarm blocking immediately */
    _server->on(GATEWAY_SERVICE_PATH_END_ALARMBLOCKING,
                HTTP_POST,
                _securityManager->wrapRequest(std::bind(&GeniusGateway::_handleEndBlocking, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_ADMIN));

    /* Register endpoint to start a ConfigCheckProbe RSSI survey (measure direct-reachable modules) */
    _server->on(GATEWAY_SERVICE_PATH_PROBE,
                HTTP_POST,
                _securityManager->wrapRequest(std::bind(&GeniusGateway::_handleStartProbe, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_ADMIN));

    /* Register endpoint to finalize the running ConfigCheckProbe survey now (user pressed "Stop probing") */
    _server->on(GATEWAY_SERVICE_PATH_PROBE_STOP,
                HTTP_POST,
                _securityManager->wrapRequest(std::bind(&GeniusGateway::_handleStopProbe, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_ADMIN));

    /* Register endpoint to abort the running ConfigCheckProbe survey (user closed the progress dialog) */
    _server->on(GATEWAY_SERVICE_PATH_PROBE_CANCEL,
                HTTP_POST,
                _securityManager->wrapRequest(std::bind(&GeniusGateway::_handleCancelProbe, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_ADMIN));

    /* Register endpoint to read the last survey's discovered (unknown) responders */
    _server->on(GATEWAY_SERVICE_PATH_PROBE_DISCOVERED,
                HTTP_GET,
                _securityManager->wrapRequest(std::bind(&GeniusGateway::_handleGetDiscovered, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_AUTHENTICATED));

    /* Register endpoint to read the counters of the reception */
    _server->on(GATEWAY_SERVICE_PATH_RADIO_STATISTICS,
                HTTP_GET,
                _securityManager->wrapRequest(std::bind(&GeniusGateway::_handleGetRadioStatistics, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_ADMIN));
}

esp_err_t GeniusGateway::_handleEndAlarming(PsychicRequest *request, JsonVariant &json)
{
    if (!json.is<JsonObject>())
        return request->reply(400, "application/json", "{\"success\": false, \"reason\": \"Invalid JSON\"}");

    JsonObject jsonObject = json.as<JsonObject>();
    if (!jsonObject["alarmBlockingTime"].is<uint32_t>())
        return request->reply(400, "application/json", "{\"success\": false, \"reason\": \"Missing or invalid alarm blocking time.\"}");

    // Read seconds to block new alarms
    uint32_t blockingTimeS = jsonObject["alarmBlockingTime"].as<uint32_t>();

    if (blockingTimeS > GATEWAY_MAX_ALARM_BLOCKING_TIME_S)
    {
        ESP_LOGW(TAG, "Invalid alarm blocking time: %lu seconds. Must be between 1 and %lu seconds.", blockingTimeS, GATEWAY_MAX_ALARM_BLOCKING_TIME_S);
        return request->reply(400, "application/json", "{\"success\": false, \"reason\": \"Maximimum alarm blocking time exceeded.\"}");
    }

    std::vector<uint32_t> ended;
    if (_geniusDevices.resetAllAlarms(&ended))
    {
        _geniusDevices.mqttPublishAllDevicesState(); // Re-Publish all silenced devices' state
        _emitAlarmState();
    }

    ESP_LOGI(TAG, "All active alarms have been ended.");

    // Only the smoke detectors whose alarm was just ended are blocked; any other detector still alarms
    if (!_alarmBlocker.startBlocking(blockingTimeS, ended))
        ESP_LOGI(TAG, "No alarms blocked (blocking time %lu s, %u alarm(s) ended).", blockingTimeS, (unsigned)ended.size());

    return request->reply(200, "application/json", "{\"success\": true}");
}

esp_err_t GeniusGateway::_handleEndBlocking(PsychicRequest *request)
{
    esp_err_t ret = _alarmBlocker.endBlocking(); // raises the blocked alarms that still last
    if (ret != ESP_OK)
    {
        ESP_LOGE(TAG, "Failed to end alarm blocking: %s", esp_err_to_name(ret));
        return request->reply(500, "application/json", "{\"success\": false, \"reason\": \"Failed to end alarm blocking.\"}");
    }

    return request->reply(200, "application/json", "{\"success\": true}");
}

void GeniusGateway::_emitAlarmState()
{
    /* Prepare event data (payload) */
    JsonDocument doc;
    JsonObject root = doc.to<JsonObject>();
    root["isAlarming"] = _geniusDevices.isAlarming();

    /* Emit event */
    _eventSocket->emitEvent(GATEWAY_EVENT_ALARM, root);
}

void GeniusGateway::_requestAlarmStateEmit()
{
    if (_alarmEventTaskHandle != nullptr)
        xTaskNotify(_alarmEventTaskHandle, EVENT_TASK_ALARM_STATE, eSetBits);
    else
        _emitAlarmState();
}

void GeniusGateway::_requestDeviceStatusEmit()
{
    if (_alarmEventTaskHandle != nullptr)
        xTaskNotify(_alarmEventTaskHandle, EVENT_TASK_DEVICE_STATUS, eSetBits);
    else
        _emitDeviceStatus();
}

void GeniusGateway::_alarmEventTask()
{
    while (1)
    {
        // Block until an event is asked for. Requests that arrive while one is being sent are
        // kept as bits and lead to one more event with the latest state.
        uint32_t requested = 0;
        xTaskNotifyWait(0, UINT32_MAX, &requested, portMAX_DELAY);
        if (requested & EVENT_TASK_ALARM_STATE)
            _emitAlarmState();
        if (requested & EVENT_TASK_DEVICE_STATUS)
            _emitDeviceStatus();
        if (requested & EVENT_TASK_DEVICE_RUNTIME)
            _geniusDevices.emitRuntimeChanges();
    }
}

void GeniusGateway::_emitDeviceStatus()
{
    JsonDocument doc;
    JsonObject root = doc.to<JsonObject>();
    root["numFaulty"] = _geniusDevices.numFaultyDevices();
    root["numBatteryLow"] = _geniusDevices.numBatteryLowDevices();

    _eventSocket->emitEvent(GATEWAY_EVENT_DEVICE_STATUS, root);
}

// ============================================================================
// ConfigCheckProbe RSSI survey
// ============================================================================

void GeniusGateway::_responderToJson(const config_check_responder_t &r, JsonObject o)
{
    o["sn"] = r.radioModuleSN;
    o["rssi"] = r.rssi;
    o["lineId"] = r.lineId;
    o["status"] = r.status;
    o["groupLine"] = r.groupLine;
    if (r.gwRssi != 0)
        o["gwRssi"] = r.gwRssi;
}

/// How well the module that sent a ConfigCheckProbe answer heard the probe, in dBm; 0: not told
static int8_t probeAnswerLevel(const cc1101_packet_t *packet)
{
    if (packet->length <= DATAPOS_CONFIG_CHECK_PROBE_LEVEL)
        return 0;
    const int8_t level = (int8_t)packet->data[DATAPOS_CONFIG_CHECK_PROBE_LEVEL];
    return (level < 0 && level != INT8_MIN) ? level : 0;
}

void GeniusGateway::_respondersToJson(const std::vector<config_check_responder_t> &list, JsonArray arr)
{
    for (const auto &r : list)
        _responderToJson(r, arr.add<JsonObject>());
}

const char *GeniusGateway::_startProbe()
{
    // Radio must be up to transmit the request and collect the responses.
    if (_cc1101Controller.getRadioState() != CC1101_RADIO_OK)
        return "Radio not ready.";
    if (_cc1101Controller.isRadioOff())
        return "Radio is switched off.";

    uint32_t sweepId = 0;
    bool started = false;

    xSemaphoreTake(_probeMutex, portMAX_DELAY);
    if (!_probeActive)
    {
        _probeActive = true;
        _probeStopRequested = false;
        _probeResponders.clear();
        sweepId = ++_probeSweepId;
        started = true;
    }
    xSemaphoreGive(_probeMutex);

    if (!started)
        return "A survey is already running.";

    // Fire the TX sweep; roll the session back if it can't be queued (e.g. radio busy).
    if (_alarmLines.transmitConfigCheckProbe() != ESP_OK)
    {
        xSemaphoreTake(_probeMutex, portMAX_DELAY);
        _probeActive = false;
        xSemaphoreGive(_probeMutex);
        return "Radio busy transmitting.";
    }

    // Wake the finalize worker: it re-broadcasts and waits out the two-sweep response window, then
    // closes the survey. Total ≈ first TX + one listening window per sweep.
    xTaskNotifyGive(_probeFinalizeTaskHandle);

    // Tell the UI a survey has started so it can show progress.
    JsonDocument doc;
    JsonObject root = doc.to<JsonObject>();
    root["phase"] = "started";
    root["sweepId"] = sweepId;
    root["windowMs"] = _probeWindowMs();
    _eventSocket->emitEvent(GATEWAY_EVENT_CONFIG_CHECK_PROBE, root);
    return nullptr;
}

esp_err_t GeniusGateway::_handleStartProbe(PsychicRequest *request)
{
    if (_radioSurvey.isRunning())
        return request->reply(409, "application/json", "{\"success\":false,\"reason\":\"A discovery of the radio survey is running.\"}");

    const char *refused = _startProbe();
    if (refused != nullptr)
    {
        JsonDocument doc;
        doc["success"] = false;
        doc["reason"] = refused;
        String body;
        serializeJson(doc, body);
        return request->reply(409, "application/json", body.c_str());
    }

    char body[96];
    snprintf(body, sizeof(body), "{\"success\":true,\"sweepId\":%lu,\"windowMs\":%lu}",
             (unsigned long)_probeSweepId, (unsigned long)_probeWindowMs());
    return request->reply(202, "application/json", body);
}

esp_err_t GeniusGateway::_handleStopProbe(PsychicRequest *request)
{
    // Ask the finalize worker to close the survey now instead of waiting out the window. Unlike a
    // cancel this keeps _probeActive set, so _finalizeProbe() runs its normal path (persist the
    // responders heard so far, emit 'done') - it just skips the unreached-marking. The worker's
    // interruptible listen picks up the flag within ~250 ms, so no result is emitted from here.
    xSemaphoreTake(_probeMutex, portMAX_DELAY);
    bool active = _probeActive;
    if (active)
        _probeStopRequested = true;
    xSemaphoreGive(_probeMutex);

    if (active)
        ESP_LOGI(TAG, "ConfigCheckProbe survey stop requested; finalizing early.");

    // Idempotent: stopping when nothing is running still succeeds (there is simply nothing to finalize).
    return request->reply(200, "application/json", "{\"success\":true}");
}

esp_err_t GeniusGateway::_handleCancelProbe(PsychicRequest *request)
{
    _cancelProbe();
    return request->reply(200, "application/json", "{\"success\":true}");
}

void GeniusGateway::_cancelProbe()
{
    uint32_t sweepId = 0;

    // Clearing _probeActive stops response recording immediately, makes the finalize worker's
    // interruptible listen bail within ~250 ms (so no further re-broadcast fires), and makes the
    // subsequent _finalizeProbe() a no-op - so the survey ends without persisting or emitting 'done'.
    xSemaphoreTake(_probeMutex, portMAX_DELAY);
    bool wasActive = _probeActive;
    if (wasActive)
    {
        _probeActive = false;
        _probeResponders.clear();
        sweepId = _probeSweepId;
    }
    xSemaphoreGive(_probeMutex);

    // Idempotent: cancelling when nothing is running is a success (the caller's intent is already met).
    if (wasActive)
    {
        ESP_LOGI(TAG, "ConfigCheckProbe survey #%lu cancelled by request.", (unsigned long)sweepId);

        // Tell the UI the survey was aborted so it can clear its progress/spinner without waiting
        // out the window or expecting a 'done' event.
        JsonDocument doc;
        JsonObject root = doc.to<JsonObject>();
        root["phase"] = "cancelled";
        root["sweepId"] = sweepId;
        _eventSocket->emitEvent(GATEWAY_EVENT_CONFIG_CHECK_PROBE, root);
    }
}

void GeniusGateway::_recordProbeResponse(const genius_packet_t *details, const cc1101_packet_t *packet)
{
    if (!details || !packet)
        return;

    // Lock-free fast path: skip the mutex entirely when no survey is running (the common case,
    // hit on every received frame). Also avoids touching _probeMutex before it is created.
    if (!_probeActive)
        return;

    int8_t rssi = cc1101_packet_rssi_dbm(packet);
    uint8_t status = (packet->length > DATAPOS_CONFIG_CHECK_PROBE_STATUS)
                         ? packet->data[DATAPOS_CONFIG_CHECK_PROBE_STATUS] : 0;
    uint8_t groupLine = (packet->length > DATAPOS_CONFIG_CHECK_PROBE_GROUPLINE)
                            ? packet->data[DATAPOS_CONFIG_CHECK_PROBE_GROUPLINE] : 0;
    const int8_t level = probeAnswerLevel(packet);

    bool isNew = false;
    config_check_responder_t snapshot = {};

    xSemaphoreTake(_probeMutex, portMAX_DELAY);
    if (_probeActive)
    {
        bool found = false;
        for (auto &r : _probeResponders)
        {
            if (r.radioModuleSN == details->origin_id)
            {
                if (rssi > r.rssi) // keep the best link observed across the sweep's repeats
                    r.rssi = rssi;
                r.status = status;
                r.groupLine = groupLine;
                r.lineCode = details->origin_line_code;
                r.lineId = details->line_id;
                if (level != 0 && (r.gwRssi == 0 || level > r.gwRssi))
                    r.gwRssi = level;
                found = true;
                break;
            }
        }
        if (!found && _probeResponders.size() < CONFIG_CHECK_PROBE_MAX_RESPONDERS)
        {
            config_check_responder_t r = {};
            r.radioModuleSN = details->origin_id;
            r.lineId = details->line_id;
            r.rssi = rssi;
            r.status = status;
            r.groupLine = groupLine;
            r.lineCode = details->origin_line_code;
            r.gwRssi = level;
            _probeResponders.push_back(r);
            isNew = true;
            snapshot = r;
        }
    }
    xSemaphoreGive(_probeMutex);

    // Surface each newly-heard module live so the UI's progress dialog fills in as answers arrive
    // (not only at finalize). Emitted once per distinct module → bounded to the responder count.
    // Done outside the mutex to keep JSON serialization / socket push off the probe lock.
    if (isNew)
    {
        JsonDocument doc;
        JsonObject root = doc.to<JsonObject>();
        root["phase"] = "responder";
        root["sweepId"] = _probeSweepId; // stable during a survey; plain read is fine
        root["known"] = _geniusDevices.isRadioModuleKnown(snapshot.radioModuleSN);
        _responderToJson(snapshot, root["responder"].to<JsonObject>());
        _eventSocket->emitEvent(GATEWAY_EVENT_CONFIG_CHECK_PROBE, root);
    }
}

bool GeniusGateway::_probeListen(TickType_t total)
{
    // Poll in short slices instead of one long vTaskDelay so a cancel (_probeActive → false) or an
    // early stop (_probeStopRequested) wakes us promptly - within ~250 ms - rather than blocking out
    // the full window. Returns false when the wait was cut short by either.
    const TickType_t step = pdMS_TO_TICKS(250);
    for (TickType_t waited = 0; waited < total; waited += step)
    {
        vTaskDelay(step);
        if (!_probeActive || _probeStopRequested)
            return false; // cancelled or stopped mid-window
    }
    return true;
}

void GeniusGateway::_probeFinalizeTask()
{
    ESP_LOGI(TAG, "ConfigCheckProbe finalize task started.");
    const TickType_t listenTicks = pdMS_TO_TICKS(CONFIG_CHECK_PROBE_COLLECT_MS);
    while (1)
    {
        // Woken by _handleStartProbe right after it fired sweep 1: listen a full window after each
        // sweep, re-broadcasting between windows to catch nodes that missed or answered late. RX
        // collects for the whole time.
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        for (uint8_t sweep = 1; sweep < CONFIG_CHECK_PROBE_SWEEPS && _probeActive && !_probeStopRequested; sweep++)
        {
            if (!_probeListen(listenTicks))
                break; // survey cancelled or stopped early
            if (_alarmLines.transmitConfigCheckProbe() != ESP_OK)
                ESP_LOGW(TAG, "ConfigCheckProbe re-broadcast (sweep %u) failed to queue.", (unsigned)(sweep + 1));
        }
        if (_probeActive && !_probeStopRequested)
            _probeListen(listenTicks);
        _finalizeProbe(); // cancelled → no-op; stopped early → finalizes without unreached-marking
    }
}

void GeniusGateway::_finalizeProbe()
{
    std::vector<config_check_responder_t> responders;
    uint32_t sweepId = 0;
    bool stoppedEarly = false;

    xSemaphoreTake(_probeMutex, portMAX_DELAY);
    if (!_probeActive)
    {
        _probeStopRequested = false; // cancelled: discard and clear the flag for the next survey
        xSemaphoreGive(_probeMutex);
        return; // already finalized (e.g. cancelled, or a duplicate fire)
    }
    responders = _probeResponders; // kept until the next survey: the discovery of the radio survey reads them
    _probeActive = false;
    stoppedEarly = _probeStopRequested;
    _probeStopRequested = false;
    sweepId = _probeSweepId;
    xSemaphoreGive(_probeMutex);

    // Known modules that answered → update; unknown answerers → discovered list for the UI.
    std::vector<config_check_responder_t> discovered;
    std::vector<uint32_t> reached;
    uint32_t knownUpdated = 0;
    time_t now = time(nullptr);

    for (const auto &r : responders)
    {
        if (_geniusDevices.updateRadioModuleRssi(r.radioModuleSN, r.rssi, now))
        {
            knownUpdated++;
            reached.push_back(r.radioModuleSN);
        }
        else
            discovered.push_back(r);
    }

    // Stamp every other known module as "range-tested, no response" (rssi = 0 sentinel) so the UI
    // can tell "out of range this survey" apart from "never tested". Skipped on an early stop: the
    // survey was cut short, so a silent module isn't reliably out of range - we'd write a misleading
    // sentinel. A full survey always runs it, recording that all known modules were probed.
    uint32_t unreached = stoppedEarly ? 0 : _geniusDevices.markRadioModulesUnreached(reached, now);

    if (knownUpdated > 0 || unreached > 0)
        _geniusDevices.persistRssiSurvey(); // single flash write for the whole survey

    xSemaphoreTake(_probeMutex, portMAX_DELAY);
    _probeDiscovered.swap(discovered);
    size_t discoveredCount = _probeDiscovered.size();
    xSemaphoreGive(_probeMutex);

    ESP_LOGI(TAG, "ConfigCheckProbe survey #%lu %s: %u responder(s), %lu reached, %lu unreached, %u discovered.",
             (unsigned long)sweepId, stoppedEarly ? "stopped early" : "done", (unsigned)responders.size(),
             (unsigned long)knownUpdated, (unsigned long)unreached, (unsigned)discoveredCount);

    // Emit the result. The UI refetches /rest/gateway-devices on this event to pick up the
    // persisted RSSI of known devices, and uses "discovered" to offer adding unknown modules.
    JsonDocument doc;
    JsonObject root = doc.to<JsonObject>();
    root["phase"] = "done";
    root["sweepId"] = sweepId;
    root["stopped"] = stoppedEarly; // survey ended early by user request (label "Stopped" vs "Complete")
    root["responderCount"] = (uint32_t)responders.size();
    root["knownUpdated"] = knownUpdated;
    JsonArray all = root["responders"].to<JsonArray>();
    _respondersToJson(responders, all);
    JsonArray disc = root["discovered"].to<JsonArray>();
    xSemaphoreTake(_probeMutex, portMAX_DELAY);
    _respondersToJson(_probeDiscovered, disc);
    xSemaphoreGive(_probeMutex);
    _eventSocket->emitEvent(GATEWAY_EVENT_CONFIG_CHECK_PROBE, root);
}

esp_err_t GeniusGateway::_handleGetDiscovered(PsychicRequest *request)
{
    PsychicJsonResponse response = PsychicJsonResponse(request, false);
    JsonObject root = response.getRoot();

    xSemaphoreTake(_probeMutex, portMAX_DELAY);
    root["sweepId"] = _probeSweepId;
    root["active"] = _probeActive;
    JsonArray arr = root["discovered"].to<JsonArray>();
    _respondersToJson(_probeDiscovered, arr);
    xSemaphoreGive(_probeMutex);

    return response.send();
}

esp_err_t GeniusGateway::_handleGetRadioStatistics(PsychicRequest *request)
{
    PsychicJsonResponse response = PsychicJsonResponse(request, false);
    JsonObject root = response.getRoot();

    cc1101_rx_statistics_t radio;
    cc1101_get_rx_statistics(&radio);

    root["uptime"] = (uint32_t)(esp_timer_get_time() / 1000000ULL); // the counters start with the gateway
    root["packets"] = radio.packets;
    root["repetitions"] = _repetitions.load();
    root["checksumErrors"] = radio.checksum_errors;
    root["fifoOverflows"] = radio.fifo_overflows;
    root["receiverRestarts"] = radio.receiver_restarts;
    root["notHandled"] = _handleLeftOut.load();
    root["notLogged"] = _wsLogger.leftOut();

    return response.send();
}

void GeniusGateway::_mqttPublishTask()
{
    ESP_LOGI(TAG, "HA publish task started, waiting for MQTT connect notifications.");
    while (1)
    {
        // Block indefinitely until onConnect or the packet reception sends a notification
        uint32_t requests = 0;
        xTaskNotifyWait(0, UINT32_MAX, &requests, portMAX_DELAY);

        if (requests & MQTT_PUBLISH_NOTIFY_CONNECT)
        {
            ESP_LOGI(TAG, "MQTT connected - publishing all app-specific devices.");
            _geniusDevices.mqttPublishAllDevices(false); // Full republish on connect: broker state unknown after reconnect
            _geniusDevices.mqttPublishSimpleAlarmState();
            _geniusDevices.mqttPublishSimpleFaultState();
            ESP_LOGI(TAG, "HA publish complete.");
        }

        if (requests & MQTT_PUBLISH_NOTIFY_ADDED)
        {
            // Sub-devices for what the packet reception added; published at once if MQTT is up,
            // else with everything else on the next connect
            ESP_LOGI(TAG, "Publishing smoke detectors added from radio packets and adopted alarm lines.");
            _geniusDevices.mqttPublishAllDevices();
            _alarmLines.syncHaSubDevices();
        }
    }
}

void GeniusGateway::_requestHaPublishOfAdded()
{
    if (_mqttPublishTaskHandle != nullptr)
        xTaskNotify(_mqttPublishTaskHandle, MQTT_PUBLISH_NOTIFY_ADDED, eSetBits);
}

void GeniusGateway::_handleStatusChange(const genius_packet_t &details)
{
    const uint32_t detectorSN = details.detector_sn;

    // Status changes the gateway transmits itself (e.g. alarms fired from the UI) carry its own ID
    if (detectorSN == GATEWAY_ID)
        return;

    /* ---- Alarm bit: alarm start / stop ---- */
    bool alarmSet = details.status_set & GENIUS_STATUS_ALARM;
    const bool alarmCleared = details.status_cleared & GENIUS_STATUS_ALARM;

    // Blocking time after "End all alarms": the alarm of a detector whose alarm was ended is held
    // back - and raised when the blocking time is over, should it still last
    if (alarmSet && _alarmBlocker.blockAlarm(detectorSN))
        alarmSet = false;
    if (alarmCleared)
        _alarmBlocker.alarmEnded(detectorSN);

    if (alarmSet)
    {
        bool isDetectorKnown = _geniusDevices.isSmokeDetectorKnown(detectorSN);

        bool deviceAdded = false;
        if (!isDetectorKnown && _gatewaySettings.isAlertOnUnknownDetectorsEnabled())
        {
            deviceAdded = _geniusDevices.AddGeniusDevice(details.origin_id, detectorSN);
            isDetectorKnown = true; // Now we know the detector, as it was intentionally added
            // The alarm line of this very packet: it was looked for before the detector existed
            if (deviceAdded)
                _geniusDevices.learnAlarmLine(details.origin_id, details.sender_id, details.line_id,
                                              details.origin_line_code);
        }

        if (isDetectorKnown)
        {
            const GeniusDevice *dev = _geniusDevices.setAlarm(detectorSN);
            if (dev)
            {
                if (deviceAdded)
                    _requestHaPublishOfAdded(); // New device: config + state, published by the HA publish task
                else
                    _geniusDevices.mqttPublishDeviceState(detectorSN); // Known device: publish only this device's state
            }
        }
    }
    else if (alarmCleared)
    {
        const GeniusDevice *dev = _geniusDevices.resetAlarm(detectorSN, GAE_BY_SMOKE_DETECTOR);
        if (dev)
            _geniusDevices.mqttPublishDeviceState(detectorSN); // Publish only this device's state
    }

    if (alarmSet || alarmCleared)
    {
        /* Emit alarm state to front end */
        _requestAlarmStateEmit(); // sent by the alarm event task, not from the reception task
    }

    /* ---- Every other status flag: battery low, faults, ... including flags not known yet ---- */
    const uint16_t statusSet = details.status_set & GENIUS_STATUS_TRACKED_MASK;
    const uint16_t statusCleared = details.status_cleared & GENIUS_STATUS_TRACKED_MASK;
    if (statusSet == 0 && statusCleared == 0)
        return;

    // Only registered detectors get a status - unknown ones are never added from a status change.
    if (!_geniusDevices.isSmokeDetectorKnown(detectorSN))
    {
        ESP_LOGW(TAG, "Status change (set 0x%04X, cleared 0x%04X) of unknown smoke detector %lu ignored.",
                 statusSet, statusCleared, detectorSN);
        return;
    }

    // Idempotent: the many mesh-forwarded copies of one change only act on the first one.
    _geniusDevices.applyStatusChange(detectorSN, statusSet, statusCleared);
}

void GeniusGateway::_handle_packets()
{
    cc1101_packet_t packet;

    while (1)
    {
        if (xQueueReceive(_handleQueue, &packet, portMAX_DELAY) != pdTRUE)
            continue;

        packet.data = &packet.buffer[1]; // the copy has a buffer of its own
        _handlePacket(packet);

        // Caught up again: say how many packets were not handled
        const uint32_t leftOut = _handleLeftOut;
        if (leftOut != _handleLeftOutReported && uxQueueMessagesWaiting(_handleQueue) == 0)
        {
            ESP_LOGW(TAG, "%lu radio packets were received but not handled - the queue to the handling task was full.",
                     (unsigned long)(leftOut - _handleLeftOutReported));
            _handleLeftOutReported = leftOut;
        }
    }
}

void GeniusGateway::_handlePacket(cc1101_packet_t &packet)
{
    genius_packet_t packet_details;
    if (genius_analyze_packet(packet.data, packet.length, &packet_details))
    {
        // Whatever the frame says: its originator and its sender are there.
        // Ends "reported missing" for their detectors (no-op otherwise).
        // For supervised modules the time and the signal are kept as well; the
        // web clients are told by the event task, not from here.
        if (packet_details.origin_id != 0 &&
            _geniusDevices.moduleHeard(packet_details.origin_id, packet_details.sender_id,
                                       cc1101_packet_rssi_dbm(&packet)) &&
            _alarmEventTaskHandle != nullptr)
        {
            xTaskNotify(_alarmEventTaskHandle, EVENT_TASK_DEVICE_RUNTIME, eSetBits);
        }

        // A module that passes a frame on which it received from the originator itself hears
        // that module - whatever the frame is, also one of a type not known yet. A copy that
        // went through more hands says nothing about who heard whom.
        if (packet_details.hops == 1)
            _radioSurvey.passedOn(packet_details.sender_id, packet_details.origin_id,
                                  cc1101_packet_rssi_dbm(&packet), packet_details.sender_line_code);

        // A packet names the alarm line of the module it comes from; a registered
        // detector takes it over. Left out: the frames whose line field is not the
        // originator's own line - commissioning (the line is being assigned) and
        // the probe requests and commissioning probes (addressed to every line).
        switch (packet_details.type)
        {
        case HPT_STATUS_CHANGE:
        case HPT_LINE_TEST_START:
        case HPT_LINE_TEST_STOP:
        case HPT_NETWORK_TEST_START:
        case HPT_CONFIG_CHECK_PROBE_RESPONSE:
        case HPT_SUPERVISION_SERIES:
        case HPT_MODULE_MISSING:
        case HPT_SUPERVISION_ROLL_CALL:
        case HPT_MODULE_PRESENT:
        case HPT_LINE_CLOCK:
        case HPT_MOUNT_EVENT:
            _geniusDevices.learnAlarmLine(packet_details.origin_id, packet_details.sender_id, packet_details.line_id,
                                          packet_details.origin_line_code);
            // A line whose detectors do not tell the line setting takes it from the packet. Not
            // from a gateway: it does not know the rotary position (A.0 up to v1.6.0).
            if (packet_details.origin_id != GATEWAY_ID)
                _alarmLines.learnLineCode(packet_details.line_id, packet_details.origin_line_code);
            // The radio survey keeps the line of the modules it holds, registered or not
            _radioSurvey.learnLine(packet_details.origin_id, packet_details.line_id);
            // Every line that is heard is put on the list of alarm lines - as a line that was
            // heard, not as one of the gateway (no line setting from a gateway, see above)
            _alarmLines.noteLineHeard(packet_details.line_id, packet_details.origin_id != GATEWAY_ID
                                                                  ? packet_details.origin_line_code
                                                                  : -1);
            break;
        default:
            break;
        }

        if (packet_details.type == HPT_COMMISSIONING)
        {
            // The line a smoke detector is being assigned to was heard as well
            uint32_t newLineID = EXTRACT32(packet.data, DATAPOS_COMISSIONING_NEW_LINE_ID);
            _alarmLines.noteLineHeard(newLineID, packet_details.origin_id != GATEWAY_ID
                                                     ? packet_details.origin_line_code
                                                     : -1);
        }
        else if (packet_details.type == HPT_STATUS_CHANGE)
        {
            _handleStatusChange(packet_details);
        }
        else if (packet_details.type == HPT_LINE_TEST_START ||
                 packet_details.type == HPT_NETWORK_TEST_START)
        {
            // A test started at a smoke detector of the line is the proof an adoption waits for.
            // The start a gateway sends is none: it proves nothing about who has the detectors.
            if (packet_details.origin_id != GATEWAY_ID)
                _alarmLines.testStartHeard(packet_details.line_id, packet_details.origin_line_code);
        }
        else if (packet_details.type == HPT_MODULE_MISSING)
        {
            // Radio link supervision: the originator misses another radio module
            _geniusDevices.applyModuleMissing(packet_details.origin_id, packet_details.missing_module_sn);
            _radioSurvey.moduleMissing(packet_details.origin_id, packet_details.missing_module_sn);
        }
        else if (packet_details.type == HPT_MODULE_PRESENT)
        {
            // Radio link supervision: the originator hears a module that was reported missing
            _geniusDevices.applyModulePresent(packet_details.origin_id, packet_details.present_module_sn);
            _radioSurvey.modulePresent(packet_details.origin_id, packet_details.present_module_sn);
        }
        else if (packet_details.type == HPT_SUPERVISION_SERIES)
        {
            // Radio link supervision: the daily sign of life of a module, never passed on
            _radioSurvey.supervisionSeries(packet_details.origin_id, packet_details.sender_id == packet_details.origin_id,
                                           cc1101_packet_rssi_dbm(&packet), packet_details.origin_line_code);
        }
        else if (packet_details.type == HPT_MOUNT_EVENT)
        {
            // Old FM Pro: its detector was taken off its base or put back (activity log only)
            _geniusDevices.applyMountEvent(packet_details.origin_id, packet_details.mount_event);
        }
        else if (packet_details.type == HPT_CONFIG_CHECK_PROBE_RESPONSE)
        {
            // Collect the responder into the active ConfigCheckProbe survey (no-op if
            // no survey is running). RSSI comes from this frame's appended status byte.
            _recordProbeResponse(&packet_details, &packet);
            // The radio survey keeps how well the gateway hears the module, whoever asked
            // The line code from the header: the byte at offset 30 of the answer is not one (FM Basis X)
            // How well the module heard the probe counts only for a probe of this gateway
            _radioSurvey.signalProbeResponse(packet_details.origin_id, packet_details.sender_id == packet_details.origin_id,
                                             cc1101_packet_rssi_dbm(&packet), packet_details.line_id,
                                             packet_details.origin_line_code, _probeActive ? probeAnswerLevel(&packet) : 0);
        }
        else if (packet_details.type == HPT_COMMISSIONING_PROBE_REQUEST)
        {
            // After the start of a line or network test every module asks who hears it ...
            _radioSurvey.probeRequest(packet_details.origin_id, packet_details.sender_id == packet_details.origin_id,
                                      cc1101_packet_rssi_dbm(&packet), packet_details.origin_line_code,
                                      packet_details.sequence);
        }
        else if (packet_details.type == HPT_COMMISSIONING_PROBE_RESPONSE)
        {
            // ... and every module that hears the request answers it: the answer names both
            _radioSurvey.probeResponse(packet_details.origin_id, packet_details.requester_sn,
                                       packet_details.sender_id == packet_details.origin_id,
                                       cc1101_packet_rssi_dbm(&packet), packet_details.origin_line_code);
        }
    }
}

void GeniusGateway::_rx_packets()
{
    cc1101_packet_t packet;
    // Buffer for alarm line names - sized for reasonable line name lengths

    ESP_LOGI(pcTaskGetName(0), "Started.");

    while (1)
    {
        /* Wait (blocking) until being notified (by ISR), that a packet has been received.
           Note: the parameter 'xClearCountOnExit' is pdTRUE, which has the effect of
           clearing the task's notification value back to 0, making the notification
           value act like a binary semaphore. More than one notification - packets that ended
           while the last one was handled - means the same as one: look into the FIFO. */
        if (ulTaskNotifyTakeIndexed(RX_TASK_NOTIFICATION_INDEX, pdTRUE, RX_TASK_MAX_WAITING_TICKS) >= 1)
        {
            // Temprarily disable RX Monitoring
            _cc1101Controller.disableRXMonitoring();

            // Fetch the packet
            if (cc1101_receive_data(&packet) == ESP_OK)
            {
                // Duplicate detection using optimized XOR hash
                bool isDuplicate = false;
                if (packet.length > 3)
                {
                    // Skip first 3 bytes of packet data: byte 1 is always 0x02 and bytes 2-3 are the
                    // Remaining-TX-Time field, which changes on every repetition of the same logical packet
                    uint32_t currentHash = Utils::xorHash(packet.data + 3, packet.length - 3);

                    if (_hasLastPacketHash && currentHash == _lastPacketHash)
                    {
                        isDuplicate = true;
                        _repetitions++;
                        ESP_LOGD(TAG, "Duplicate packet detected (hash: 0x%08X)", currentHash);
                    }
                    else
                    {
                        _lastPacketHash = currentHash;
                        _hasLastPacketHash = true;
                        ESP_LOGV(TAG, "New packet hash: 0x%08X", currentHash);
                    }
                }

                // A packet that is new - not the repetition of the one before - goes to the task that
                // handles it. Nothing is handled here: handling takes the locks of the device list and
                // of the alarm lines and publishes over MQTT, and whoever holds one of those locks
                // would hold up the reception (the whole device list read over REST: 200 ms).
                if (!isDuplicate && (_handleQueue == nullptr || xQueueSend(_handleQueue, &packet, 0) != pdTRUE))
                {
                    // Not taken: the next copy must not pass for a repetition of a packet that was
                    // never handled
                    _hasLastPacketHash = false;
                    _handleLeftOut++;
                }

                /* Send data to WebSocket logger - log ALL packets including duplicates */
                _wsLogger.logPacket(&packet);
            }

            // Re-enable RX Monitoring
            _cc1101Controller.enableRXMonitoring();
        }
        else
        {
            /* The call to ulTaskNotifyTake() timed out, if ulTaskNotifyTakeIndexed()
             * was called with xTicksToWait set to a value < portMAX_DELAY. */
            vTaskDelay(1);
        }

        /* The copies of a frame follow each other without a pause: the next one reaches the FIFO
         * 1.9 ms after the end of this one, and handling the first copy of a change takes longer.
         * So there usually are bytes in the FIFO by now - they are left alone, the end of their
         * packet is announced as usual. (Up to v1.6.2 the FIFO was emptied on any data: that cut
         * off the second copy of every change, and the repair after it cost the third.) Only an
         * overflow empties the FIFO. A packet that came in completely meanwhile is fetched in the
         * next round. */
        if (cc1101_recover_rx_fifo())
            xTaskNotifyGiveIndexed(xTaskGetCurrentTaskHandle(), RX_TASK_NOTIFICATION_INDEX);
    }

    // never reach here
    vTaskDelete(NULL);
}
