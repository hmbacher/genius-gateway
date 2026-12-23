/// @file WSLogger.cpp
/// @brief Implementation of WebSocket logger for CC1101 packet streaming
/// 
/// @copyright Copyright (c) 2024-2025 Genius Gateway Project
/// @license AGPL-3.0 with Commons Clause
/// 
/// This file is part of Genius Gateway.
/// 
/// This program is free software: you can redistribute it and/or modify
/// it under the terms of the GNU Affero General Public License as published by
/// the Free Software Foundation, either version 3 of the License, or
/// (at your option) any later version, with the Commons Clause restriction.
/// 
/// "Commons Clause" License Condition v1.0
/// The Software is provided to you by the Licensor under the License,
/// as defined below, subject to the following condition:
/// Without limiting other conditions in the License, the grant of rights
/// under the License will not include, and the License does not grant to you,
/// the right to Sell the Software.
/// 
/// This program is distributed in the hope that it will be useful,
/// but WITHOUT ANY WARRANTY; without even the implied warranty of
/// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
/// GNU Affero General Public License for more details.
/// 
/// See https://github.com/hmbacher/genius-gateway/blob/main/LICENSE for details.

#include <WSLogger.h>
#include <lwip/sockets.h>

WSLogger::WSLogger(ESP32SvelteKit *sveltekit) : _sveltekit(sveltekit),
                                                _server(sveltekit->getServer()),
                                                _securityManager(sveltekit->getSecurityManager()),
                                                _settings(sveltekit)
{
    _clientsMutex = xSemaphoreCreateMutex();
}

void WSLogger::begin()
{
    // Initialize/Load settings
    _settings.begin();

    // The reception task hands the packets over here; a task of its own sends them
    // FreeRTOS takes the memory of a queue from the internal RAM unless told otherwise - 80 KB of it would
    // starve the network stack. With PSRAM the queue is put there by name; without, it stays small.
    _queue = psramFound()
                 ? xQueueCreateWithCaps(WEB_SOCKET_LOGGER_QUEUE_LENGTH, sizeof(cc1101_packet_t), MALLOC_CAP_SPIRAM)
                 : xQueueCreate(WEB_SOCKET_LOGGER_QUEUE_LENGTH_NO_PSRAM, sizeof(cc1101_packet_t));
    if (_queue != nullptr)
        xTaskCreatePinnedToCore(_sendTaskImpl, "ws-logger", WEB_SOCKET_LOGGER_TASK_STACK, this,
                                WEB_SOCKET_LOGGER_TASK_PRIORITY, &_sendTaskHandle, ESP32SVELTEKIT_RUNNING_CORE);
    if (_queue == nullptr || _sendTaskHandle == nullptr)
        ESP_LOGE(WSLogger::TAG, "No queue or no task for the logger clients - they get no packets.");

    // Check if connection is allowed
    _webSocket.setFilter([this](PsychicRequest *request) -> bool
                         {
        // Check if WSLogger is enabled
        if (!_settings.isEnabled())
        {
            // If WebSocket Logger is disabled, reject the connection
            ESP_LOGV(WSLogger::TAG, "WebSocket Logger is disabled, rejecting connection.");
            return false;
        }

        // The filter also runs for every frame of an open connection, with a request that has
        // neither a URI nor a method. The connection was admitted at its handshake.
        if (request->uri().isEmpty() && request->method() == HTTP_DELETE)
            return true;

        // A connection request: only with the access token of a user or the logger token
        return _admit(request); });

    // Registring event handler for WebSocket event OnOpen
    _webSocket.onOpen([this](PsychicWebSocketClient *client)
                      {
        // Packets are pushed by the sending task - see _send()
        EventSocket::setSendTimeout(client->socket(), WEB_SOCKET_LOGGER_SEND_TIMEOUT_MS);
        transmitId(client);

        // Listed on the WebSocket Logger page until it closes
        const int socket = client->socket();
        WSLoggerClient entry;
        entry.address = client->remoteIP().toString();
        struct sockaddr_in6 peer;
        socklen_t peerSize = sizeof(peer);
        if (getpeername(socket, (struct sockaddr *)&peer, &peerSize) == 0)
            entry.port = ntohs(peer.sin6_port);
        entry.connectedAt = millis();
        if (xSemaphoreTake(_clientsMutex, portMAX_DELAY) == pdTRUE)
        {
            auto pending = _pendingClients.find(socket);
            if (pending != _pendingClients.end())
            {
                // What the connection request told: name, User-Agent and who the client is
                entry.name = pending->second.name;
                entry.userAgent = pending->second.userAgent;
                entry.user = pending->second.user;
                entry.token = pending->second.token;
                entry.byLoggerToken = pending->second.byLoggerToken;
                _pendingClients.erase(pending);
            }
            _clients[socket] = entry;
            _clientCount = _clients.size();
            xSemaphoreGive(_clientsMutex);
        }

        ESP_LOGI(WSLogger::TAG, "ws[%s][%u] connect", client->remoteIP().toString().c_str(), client->socket());
        ESP_LOGV(WSLogger::TAG, "Number of connected clients: %d", _webSocket.count()); });

    // Registering event handler for WebSocket event OnClose
    _webSocket.onClose([this](PsychicWebSocketClient *client)
                       {
        ESP_LOGI(WSLogger::TAG, "ws[%s][%u] disconnect", client->remoteIP().toString().c_str(), client->socket());
        if (xSemaphoreTake(_clientsMutex, portMAX_DELAY) == pdTRUE)
        {
            _clients.erase(client->socket());
            _pendingClients.erase(client->socket());
            _clientCount = _clients.size();
            xSemaphoreGive(_clientsMutex);
        } });

    // Registering event handler for WebSocket event OnFrame
    _webSocket.onFrame([this](PsychicWebSocketRequest *request, httpd_ws_frame *frame) -> esp_err_t
                       {
        ESP_LOGV(WSLogger::TAG, "ws[%s][%u] opcode[%d]", request->client()->remoteIP().toString().c_str(), request->client()->socket(), frame->type);

        if (frame->type == HTTPD_WS_TYPE_BINARY)
        {
            ESP_LOGV(WSLogger::TAG, "ws[%s][%u] request: %s", request->client()->remoteIP().toString().c_str(), request->client()->socket(), (char *)frame->payload);
        }
        return ESP_OK; });

    // Register the WebSocket handler at the web server
    _server->on(WEB_SOCKET_LOGGER_PATH, &_webSocket);

    // Connected clients for the WebSocket Logger page
    _server->on(WEB_SOCKET_LOGGER_CLIENTS_PATH,
                HTTP_GET,
                _securityManager->wrapRequest(
                    [this](PsychicRequest *request) -> esp_err_t
                    {
                        PsychicJsonResponse response(request, false);
                        JsonObject root = response.getRoot().to<JsonObject>();
                        clientsToJson(root);
                        return response.send();
                    },
                    AuthenticationPredicates::IS_ADMIN));

    _loggerTokenInUse = _settings.accessToken();

    // The logger token, for administrators: read it, replace it by a new one, revoke it
    auto tokenAnswer = [](PsychicRequest *request, const String &token) -> esp_err_t
    {
        PsychicJsonResponse response(request, false);
        JsonObject root = response.getRoot().to<JsonObject>();
        root["token"] = token;
        return response.send();
    };
    _server->on(WEB_SOCKET_LOGGER_TOKEN_PATH, HTTP_GET,
                _securityManager->wrapRequest([this, tokenAnswer](PsychicRequest *request) -> esp_err_t
                                              { return tokenAnswer(request, _settings.accessToken()); },
                                              AuthenticationPredicates::IS_ADMIN));
    _server->on(WEB_SOCKET_LOGGER_TOKEN_PATH, HTTP_POST,
                _securityManager->wrapRequest([this, tokenAnswer](PsychicRequest *request) -> esp_err_t
                                              { return tokenAnswer(request, _settings.renewAccessToken()); },
                                              AuthenticationPredicates::IS_ADMIN));
    _server->on(WEB_SOCKET_LOGGER_TOKEN_PATH, HTTP_DELETE,
                _securityManager->wrapRequest([this, tokenAnswer](PsychicRequest *request) -> esp_err_t
                                              { return tokenAnswer(request, _settings.renewAccessToken(true)); },
                                              AuthenticationPredicates::IS_ADMIN));

    // Switched off: nothing is sent any more, so the clients do not stay connected for nothing.
    // A new or revoked logger token: the clients that came with the old one go.
    _settings.addUpdateHandler([this](const String &originId)
                               {
        if (!_settings.isEnabled())
            _closeAll();
        else
            _closeClientsNoLongerAdmitted(); },
                               false);

#if FT_ENABLED(FT_SECURITY)
    // Users, passwords or the secret changed: the clients whose access token has ended go
    _sveltekit->getSecuritySettingsService()->addUpdateHandler([this](const String &originId)
                                                              { _closeClientsNoLongerAdmitted(); },
                                                              false);
#endif

    ESP_LOGV(WSLogger::TAG, "Registered WebSocket handler: %s", WEB_SOCKET_LOGGER_PATH);
}

String WSLogger::clientId(PsychicWebSocketClient *client)
{
    return WEB_SOCKET_LOGGER_ORIGIN_CLIENT_ID_PREFIX + String(client->socket());
}

void WSLogger::logPacket(cc1101_packet_t *packet)
{
    // Runs in the reception task: no waiting, no log output
    if (_queue == nullptr || _sendTaskHandle == nullptr || _clientCount == 0 || !_settings.isEnabled())
        return;

    if (xQueueSend(_queue, packet, 0) != pdTRUE)
        _leftOut++; // the clients are too slow - the reception does not wait for them
}

void WSLogger::_sendTask()
{
    cc1101_packet_t packet;
    while (1)
    {
        if (xQueueReceive(_queue, &packet, portMAX_DELAY) != pdTRUE)
            continue;

        if (_settings.isEnabled())
            _send(&packet);

        // Caught up again: say how many packets the clients did not get
        const uint32_t leftOut = _leftOut;
        if (leftOut != _leftOutReported && uxQueueMessagesWaiting(_queue) == 0)
        {
            ESP_LOGW(WSLogger::TAG, "%lu packets were not sent to the logger clients - they did not take the packets as fast as they came.",
                     (unsigned long)(leftOut - _leftOutReported));
            _leftOutReported = leftOut;
        }
    }
}

void WSLogger::_send(cc1101_packet_t *packet)
{
    // Not sendAll(): it stops at the first client that fails and leaves that client connected,
    // so every further packet would wait for it again.
    std::vector<int> stillDropped;
    std::vector<int> sent;
    {
        // Held while the list is walked and sent to: the HTTP server changes the list as clients come
        // and go, and it must not close a socket - whose number a new connection would get - during
        // a send. Released before _clientsMutex is taken.
        PsychicClientsLock lock(_server);
        for (PsychicClient *client : _webSocket.getClientList())
        {
            if (client->_friend == nullptr)
                continue;

            const int socket = client->socket();
            if (std::find(_droppedSockets.begin(), _droppedSockets.end(), socket) != _droppedSockets.end())
            {
                stillDropped.push_back(socket); // disconnect is under way - do not wait for it again
                continue;
            }

            auto *wsClient = static_cast<PsychicWebSocketClient *>(client->_friend);
            if (wsClient->sendMessage(HTTPD_WS_TYPE_BINARY, packet, sizeof(cc1101_packet_t)) != ESP_OK)
            {
                ESP_LOGW(WSLogger::TAG, "ws[%d] did not take a packet - disconnecting the client", socket);
                stillDropped.push_back(socket);
                client->close();
            }
            else
            {
                sent.push_back(socket);
            }
        }
    }
    // Forget sockets that are closed by now; their number may be handed out again.
    _droppedSockets = std::move(stillDropped);

    // Count after sending - the lock is never held while waiting for a client
    if (!sent.empty() && xSemaphoreTake(_clientsMutex, portMAX_DELAY) == pdTRUE)
    {
        for (int socket : sent)
        {
            auto entry = _clients.find(socket);
            if (entry != _clients.end())
            {
                entry->second.packets++;
                entry->second.bytes += sizeof(cc1101_packet_t);
            }
        }
        xSemaphoreGive(_clientsMutex);
    }
}

void WSLogger::clientsToJson(JsonObject &root)
{
    root["enabled"] = _settings.isEnabled();
    JsonArray list = root["clients"].to<JsonArray>();
    const uint32_t now = millis();
    if (xSemaphoreTake(_clientsMutex, portMAX_DELAY) == pdTRUE)
    {
        for (const auto &[socket, c] : _clients)
        {
            JsonObject item = list.add<JsonObject>();
            item["id"] = socket;
            item["address"] = c.address;
            item["port"] = c.port;
            if (!c.name.isEmpty())
                item["name"] = c.name;
            if (!c.userAgent.isEmpty())
                item["userAgent"] = c.userAgent;
            if (!c.user.isEmpty())
                item["user"] = c.user;
            if (c.byLoggerToken)
                item["loggerToken"] = true;
            item["connectedMs"] = now - c.connectedAt;
            item["packets"] = c.packets;
            item["bytes"] = c.bytes;
        }
        xSemaphoreGive(_clientsMutex);
    }
}

String WSLogger::_queryValue(const char *query, const char *key, size_t max)
{
    char value[max + 1];
    const esp_err_t found = httpd_query_key_value(query, key, value, sizeof(value));
    return found == ESP_OK ? String(value) : String();
}

/// Compares all of both texts whatever they hold, so the time taken tells nothing about the token
static bool sameToken(const String &given, const String &expected)
{
    uint8_t difference = given.length() == expected.length() ? 0 : 1;
    for (size_t i = 0; i < expected.length(); i++)
        difference |= (uint8_t)expected[i] ^ (uint8_t)(i < given.length() ? given[i] : 0);
    return difference == 0;
}

bool WSLogger::_admit(PsychicRequest *request)
{
    WSLoggerClient entry;
    entry.userAgent = request->header("User-Agent");
    if (entry.userAgent.length() > WEB_SOCKET_LOGGER_USER_AGENT_MAX)
        entry.userAgent = entry.userAgent.substring(0, WEB_SOCKET_LOGGER_USER_AGENT_MAX);

    String token;
    httpd_req_t *req = request->request();
    const size_t queryLength = httpd_req_get_url_query_len(req);
    if (queryLength > 0 && queryLength < WEB_SOCKET_LOGGER_QUERY_MAX)
    {
        char query[queryLength + 1];
        if (httpd_req_get_url_query_str(req, query, sizeof(query)) == ESP_OK)
        {
            char name[WEB_SOCKET_LOGGER_CLIENT_NAME_MAX * 3 + 1];
            const esp_err_t found = httpd_query_key_value(query, WEB_SOCKET_LOGGER_CLIENT_PARAM, name, sizeof(name));
            if (found == ESP_OK || found == ESP_ERR_HTTPD_RESULT_TRUNC)
                entry.name = _cleanName(String(name));
            token = _queryValue(query, ACCESS_TOKEN_PARAMATER, WEB_SOCKET_LOGGER_TOKEN_MAX);
        }
    }
    // A tool can send the token as a header instead; a browser cannot
    if (token.isEmpty() && request->hasHeader(AUTHORIZATION_HEADER))
    {
        const String value = request->header(AUTHORIZATION_HEADER);
        if (value.startsWith(AUTHORIZATION_HEADER_PREFIX))
            token = value.substring(AUTHORIZATION_HEADER_PREFIX_LEN);
    }

#if FT_ENABLED(FT_SECURITY)
    {
        Authentication authentication = _securityManager->authenticateToken(token);
        if (authentication.authenticated)
        {
            entry.user = authentication.user->username;
            entry.token = token;
        }
        else
        {
            const String loggerToken = _settings.accessToken();
            if (loggerToken.isEmpty() || !sameToken(token, loggerToken))
                return false;
            entry.byLoggerToken = true;
        }
    }
#endif

    if (xSemaphoreTake(_clientsMutex, portMAX_DELAY) == pdTRUE)
    {
        _pendingClients[httpd_req_to_sockfd(req)] = entry;
        xSemaphoreGive(_clientsMutex);
    }
    return true;
}

void WSLogger::_closeClientsNoLongerAdmitted()
{
#if FT_ENABLED(FT_SECURITY)
    const String loggerToken = _settings.accessToken();
    std::vector<int> gone;
    if (xSemaphoreTake(_clientsMutex, portMAX_DELAY) == pdTRUE)
    {
        // Whoever came with the logger token goes when it is replaced or revoked
        const bool loggerTokenChanged = loggerToken != _loggerTokenInUse;
        _loggerTokenInUse = loggerToken;
        for (const auto &[socket, c] : _clients)
        {
            if (c.byLoggerToken)
            {
                if (loggerTokenChanged)
                    gone.push_back(socket);
            }
            else
            {
                Authentication authentication = _securityManager->authenticateToken(c.token);
                if (!authentication.authenticated)
                    gone.push_back(socket);
            }
        }
        xSemaphoreGive(_clientsMutex);
    }
    PsychicClientsLock lock(_server);
    for (PsychicClient *client : _webSocket.getClientList())
    {
        if (std::find(gone.begin(), gone.end(), client->socket()) != gone.end())
        {
            ESP_LOGI(WSLogger::TAG, "ws[%d] its token is no longer valid - disconnecting the client", client->socket());
            client->close();
        }
    }
#endif
}

void WSLogger::_closeAll()
{
    PsychicClientsLock lock(_server);
    for (PsychicClient *client : _webSocket.getClientList())
    {
        ESP_LOGI(WSLogger::TAG, "ws[%d] logger switched off - disconnecting the client", client->socket());
        client->close();
    }
}

String WSLogger::_cleanName(const String &raw)
{
    String name;
    for (size_t i = 0; i < raw.length() && name.length() < WEB_SOCKET_LOGGER_CLIENT_NAME_MAX; i++)
    {
        char c = raw[i];
        if (c == '+')
        {
            c = ' ';
        }
        else if (c == '%' && i + 2 < raw.length())
        {
            c = (char)strtol(raw.substring(i + 1, i + 3).c_str(), nullptr, 16);
            i += 2;
        }
        if (c >= 0x20 && c < 0x7F)
            name += c;
    }
    name.trim();
    return name;
}

void WSLogger::transmitId(PsychicWebSocketClient *client)
{
    JsonDocument jsonDocument;
    JsonObject root = jsonDocument.to<JsonObject>();
    root["type"] = "id";
    root["id"] = clientId(client);

    // serialize the json to a string
    String buffer;
    serializeJson(jsonDocument, buffer);
    client->sendMessage(buffer.c_str());
}
