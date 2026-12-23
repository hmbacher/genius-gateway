/**
 *   ESP32 SvelteKit
 *
 *   A simple, secure and extensible framework for IoT projects for ESP32 platforms
 *   with responsive Sveltekit front-end built with TailwindCSS and DaisyUI.
 *   https://github.com/theelims/ESP32-sveltekit
 *
 *   Copyright (C) 2018 - 2023 rjwats
 *   Copyright (C) 2025 theelims
 *
 *   All Rights Reserved. This software may be modified and distributed under
 *   the terms of the LGPL v3 license. See the LICENSE file for details.
 **/

#include <ESP32SvelteKit.h>
#include <AppVersion.h>

ESP32SvelteKit::ESP32SvelteKit(PsychicHttpServer *server, unsigned int numberEndpoints) : _server(server),
                                                                                          _numberEndpoints(numberEndpoints),
                                                                                          _featureService(server, &_socket),
                                                                                          _securitySettingsService(server, &ESPFS),
                                                                                          _wifiSettingsService(server, &ESPFS, &_securitySettingsService, &_socket),
                                                                                          _wifiScanner(server, &_securitySettingsService),
                                                                                          _wifiStatus(server, &_securitySettingsService),
                                                                                          _apSettingsService(server, &ESPFS, &_securitySettingsService),
                                                                                          _apStatus(server, &_securitySettingsService, &_apSettingsService),
                                                                                          _socket(server, &_securitySettingsService, AuthenticationPredicates::IS_AUTHENTICATED),
                                                                                          _notificationService(&_socket),
                                                                                          _logService(server, &ESPFS, &_securitySettingsService, &_socket),
#if FT_ENABLED(FT_NTP)
                                                                                          _ntpSettingsService(server, &ESPFS, &_securitySettingsService),
                                                                                          _ntpStatus(server, &_securitySettingsService),
#endif
#if FT_ENABLED(FT_UPLOAD_FIRMWARE)
                                                                                          _uploadFirmwareService(server, &_securitySettingsService, &_socket),
#endif
#if FT_ENABLED(FT_DOWNLOAD_FIRMWARE)
                                                                                          _downloadFirmwareService(server, &_securitySettingsService, &_socket),
                                                                                          _githubReleaseEndpoint(server, &_securitySettingsService),
#endif
#if FT_ENABLED(FT_HOME_ASSISTANT)
                                                                                          _haService(_mqttSettingsService.getMqttClient()),
                                                                                          _haSettingsService(server, &ESPFS, &_securitySettingsService, &_haService),
                                                                                          _haUpdateService(&_haService, &_downloadFirmwareService, &_socket),
                                                                                          _haDiagnosticService(&_haService),
#endif
#if FT_ENABLED(FT_MQTT)
                                                                                          _mqttSettingsService(server, &ESPFS, &_securitySettingsService),
                                                                                          _mqttStatus(server, &_mqttSettingsService, &_securitySettingsService),
#endif
#if FT_ENABLED(FT_SECURITY)
                                                                                          _authenticationService(server, &_securitySettingsService),
#endif
#if FT_ENABLED(FT_SLEEP)
                                                                                          _sleepService(server, &_securitySettingsService),
#endif
#if FT_ENABLED(FT_BATTERY)
                                                                                          _batteryService(&_socket),
#endif
#if FT_ENABLED(FT_ANALYTICS)
                                                                                          _analyticsService(&_socket),
#endif
#if FT_ENABLED(FT_MQTT)
                                                                                          _restartService(server, &_securitySettingsService, &_mqttSettingsService),
#else
                                                                                          _restartService(server, &_securitySettingsService),
#endif
                                                                                          _factoryResetService(server, &ESPFS, &_securitySettingsService),
                                                                                          _healthCheckService(server, &_securitySettingsService),
#if FT_ENABLED(FT_COREDUMP)
                                                                                          _coreDump(server, &_securitySettingsService),
#endif
                                                                                          _systemStatus(server, &_securitySettingsService)
{
}

void ESP32SvelteKit::begin()
{
    ESP_LOGV(SVK_TAG, "Loading settings from files system");
    // A fresh/erased LittleFS partition always fails its first mount attempt
    // (the joltwallet littlefs component logs this as a scary "Corrupted dir
    // pair" error), then ESPFS.begin(true) silently reformats and remounts.
    // Suppress that internal noise and report the outcome in one clear line.
    esp_log_level_t previousLittleFsLogLevel = esp_log_level_get("esp_littlefs");
    esp_log_level_set("esp_littlefs", ESP_LOG_NONE);
    bool fsMounted = ESPFS.begin(true);
    esp_log_level_set("esp_littlefs", previousLittleFsLogLevel);

    if (!fsMounted)
    {
        ESP_LOGE(SVK_TAG, "LittleFS mount failed even after reformatting - filesystem is unusable");
    }
    else
    {
        const char *firstBootMarker = "/.fs_initialized";
        if (!ESPFS.exists(firstBootMarker))
        {
            ESP_LOGW(SVK_TAG, "LittleFS was empty (new device or flash erase) or corrupted and has been reformatted.");
            File marker = ESPFS.open(firstBootMarker, "w");
            if (marker)
            {
                marker.close();
            }
        }
        else
        {
            ESP_LOGV(SVK_TAG, "LittleFS mounted successfully");
        }
    }

    // The log first: its level and its outputs apply to everything that starts after it
    _logService.begin();

    if (_preServiceHook)
    {
        _preServiceHook();
    }

    _wifiSettingsService.initWiFi();

    // SvelteKit uses a lot of handlers, so we need to increase the max_uri_handlers
    // WWWData has 77 Endpoints, Framework has 27, and Lighstate Demo has 4
    _server->config.max_uri_handlers = _numberEndpoints;
    _server->listen(80);

#ifdef EMBED_WWW
    // Serve static resources from PROGMEM
    ESP_LOGV(SVK_TAG, "Registering routes from PROGMEM static resources");
    WWWData::registerRoutes(
        [&](const String &uri, const String &contentType, const uint8_t *content, size_t len)
        {
            // SvelteKit emits content-hashed assets under /_app/immutable/.
            // The shell (index.html) and other non-hashed assets must always
            // revalidate, otherwise a firmware upgrade ships a new backend API
            // while the browser still runs a year-old cached shell.
            const char *cacheControl = uri.startsWith("/_app/immutable/")
                                           ? "public, max-age=31536000, immutable"
                                           : "no-cache";
            PsychicHttpRequestCallback requestHandler = [contentType, content, len, cacheControl](PsychicRequest *request)
            {
                PsychicResponse response(request);
                response.setCode(200);
                response.setContentType(contentType.c_str());
                response.addHeader("Content-Encoding", "gzip");
                response.addHeader("Cache-Control", cacheControl);
                response.setContent(content, len);
                return response.send();
            };
            PsychicWebHandler *handler = new PsychicWebHandler();
            handler->onRequest(requestHandler);
            _server->on(uri.c_str(), HTTP_GET, handler);

            // Set default end-point for all non matching requests
            // this is easier than using webServer.onNotFound()
            if (uri.equals("/index.html"))
            {
                _server->defaultEndpoint->setHandler(handler);
            }
        });
#else
    // Serve static resources from /www/
    ESP_LOGV(SVK_TAG, "Registering routes from FS /www/ static resources");
    _server->serveStatic("/_app/", ESPFS, "/www/_app/");
    _server->serveStatic("/favicon.png", ESPFS, "/www/favicon.png");
    //  Serving all other get requests with "/www/index.htm"
    _server->onNotFound([](PsychicRequest *request)
                        {
        if (request->method() == HTTP_GET) {
            PsychicFileResponse response(request, ESPFS, "/www/index.html", "text/html");
            return response.send();
            // String url = "http://" + request->host() + "/index.html";
            // request->redirect(url.c_str());
        } });
#endif

    // Serve static resources from /config/ if set by platformio.ini
#if SERVE_CONFIG_FILES
    _server->serveStatic("/config/", ESPFS, "/config/");
#endif

#if defined(ENABLE_CORS)
    ESP_LOGV(SVK_TAG, "Enabling CORS headers");
    DefaultHeaders::Instance().addHeader("Access-Control-Allow-Origin", CORS_ORIGIN);
    DefaultHeaders::Instance().addHeader("Access-Control-Allow-Headers", "Accept, Content-Type, Authorization");
    DefaultHeaders::Instance().addHeader("Access-Control-Allow-Credentials", "true");
#endif

    ESP_LOGV(SVK_TAG, "Starting MDNS");
    MDNS.begin(_wifiSettingsService.getHostname().c_str());
    MDNS.setInstanceName(_appName);
    MDNS.addService("http", "tcp", 80);
    MDNS.addService("ws", "tcp", 80);
    MDNS.addServiceTxt("http", "tcp", "Firmware Version", APP_VERSION);

#ifdef SERIAL_INFO
    Serial.printf("Running Firmware Version: %s\n", APP_VERSION);
#endif

    // Start the services
    _apStatus.begin();
    _socket.begin();

    // Announce the embedded frontend's build identifier to every connecting
    // client so a stale cached UI (from before a firmware upgrade) can detect
    // the mismatch and prompt the user to reload. The frontend subscribes to
    // "app_version"; we emit once per subscriber and never again.
    _socket.registerEvent("app_version");
    _socket.onSubscribe("app_version", [this](const String &originId)
                        {
        JsonDocument doc;
        JsonObject root = doc.to<JsonObject>();
        root["version"] = APP_VERSION_FULL;
        _socket.emitEvent("app_version", root, originId.c_str(), true); });

    _notificationService.begin();
    _logService.beginEndpoints();
    _apSettingsService.begin();
    _factoryResetService.begin();
    _featureService.begin();
    _healthCheckService.begin();
    _restartService.begin();
    _systemStatus.begin();
    _wifiSettingsService.begin();
    _wifiScanner.begin();
    _wifiStatus.begin();

#if FT_ENABLED(FT_COREDUMP)
    _coreDump.begin();
#endif

#if FT_ENABLED(FT_UPLOAD_FIRMWARE)
    _uploadFirmwareService.begin();
#endif

#if FT_ENABLED(FT_DOWNLOAD_FIRMWARE)
    _downloadFirmwareService.begin();
    _githubReleaseEndpoint.begin();
#endif

#if FT_ENABLED(FT_NTP)
    _ntpSettingsService.begin();
    _ntpStatus.begin();
#endif

#if FT_ENABLED(FT_MQTT)
    _mqttSettingsService.begin();
    _mqttStatus.begin();
#endif

#if FT_ENABLED(FT_HOME_ASSISTANT)
    // Order matters: HAService starts the publish task, HASettingsService
    // applies persisted settings (enabled/prefix/identity) to HAService,
    // then HAUpdateService/HADiagnosticService register their entities.
    _haService.setStatusTopicProvider([this]()
                                      { return _mqttSettingsService.getStatusTopic(); });
    _haService.setMqttEnabledProvider([this]()
                                      { return _mqttSettingsService.isEnabled(); });
    _haService.begin();
    _haSettingsService.begin();
    _haUpdateService.begin();
    _haDiagnosticService.begin();
#endif

#if FT_ENABLED(FT_SECURITY)
    _authenticationService.begin();
    _securitySettingsService.begin();
    // A connection of the event socket is checked when it is opened. When users, passwords or the
    // secret change, the connections whose token has just ended are closed.
    _securitySettingsService.addUpdateHandler([this](const String &originId)
                                              { _socket.closeClientsWithInvalidToken(); },
                                              false);
#endif

#if FT_ENABLED(FT_SLEEP)
    _sleepService.begin();
    _sleepService.attachOnSleepCallback([&]()
                                        {   ESP_LOGI(SVK_TAG, "Attempting to stop server");
                                            for (auto client : _server->getClientList())
                                            {
                                                client->close();
                                            }
                                            vTaskDelete(_loopTaskHandle);
                                            ESP_LOGI(SVK_TAG, "Server stopped"); });
#if FT_ENABLED(FT_MQTT)
    _sleepService.attachOnSleepCallback([&]()
                                        { _mqttSettingsService.disconnect(); });
#endif
#endif

#if FT_ENABLED(FT_BATTERY)
    _batteryService.begin();
#endif

#if FT_ENABLED(FT_ANALYTICS)
    _analyticsService.begin();
#endif

    // Start the loop task
    ESP_LOGV(SVK_TAG, "Starting loop task");
    xTaskCreatePinnedToCore(
        this->_loopImpl,            // Function that should be called
        "ESP32 SvelteKit Loop",     // Name of the task (for debugging)
        4096,                       // Stack size (bytes)
        this,                       // Pass reference to this class instance
        (tskIDLE_PRIORITY + 2),     // task priority
        &_loopTaskHandle,           // Task handle
        ESP32SVELTEKIT_RUNNING_CORE // Pin to application core
    );
}

void ESP32SvelteKit::_loop()
{
    TickType_t xLastWakeTime = xTaskGetTickCount();

    bool wifi = false;
    bool ap = false;
    bool event = false;
    bool mqtt = false;

    while (1)
    {
        _wifiSettingsService.loop(); // 30 seconds
        _apSettingsService.loop();   // 10 seconds
#if FT_ENABLED(FT_MQTT)
        _mqttSettingsService.loop(); // 5 seconds
#endif
#if FT_ENABLED(FT_ANALYTICS)
        _analyticsService.loop();
#endif

        // Query the connectivity status
        wifi = _wifiStatus.isConnected();
        ap = _apStatus.isActive();
        event = _socket.getConnectedClients() > 0;
#if FT_ENABLED(FT_MQTT)
        mqtt = _mqttStatus.isConnected();
#endif

        // Update the system status
        if (wifi && mqtt)
        {
            _connectionStatus = ConnectionStatus::STA_MQTT;
        }
        else if (wifi)
        {
            _connectionStatus = event ? ConnectionStatus::STA_CONNECTED : ConnectionStatus::STA;
        }
        else if (ap)
        {
            _connectionStatus = event ? ConnectionStatus::AP_CONNECTED : ConnectionStatus::AP;
        }
        else
        {
            _connectionStatus = ConnectionStatus::OFFLINE;
        }

        // iterate over all loop functions
        for (auto &function : _loopFunctions)
        {
            function();
        }

#ifdef TELEPLOT_TASKS
        static int lastTime = 0;
        if (millis() - lastTime > 1000)
        {
            lastTime = millis();
            Serial.printf(">ESP32SveltekitTask:%i:%i\n", millis(), uxTaskGetStackHighWaterMark(NULL));
        }
#endif
        vTaskDelayUntil(&xLastWakeTime, ESP32SVELTEKIT_LOOP_INTERVAL / portTICK_PERIOD_MS);
    }
}
