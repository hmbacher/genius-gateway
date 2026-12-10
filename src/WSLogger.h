/// @file WSLogger.h
/// @brief WebSocket logger for CC1101 packet streaming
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

#pragma once

#include <ESP32SvelteKit.h>
#include <WSLoggerSettingsService.h>
#include <cc1101.h>
#include <atomic>
#include <map>
#include <freertos/idf_additions.h>

#define WEB_SOCKET_LOGGER_ORIGIN "wslogger"                   ///< WebSocket logger origin identifier
#define WEB_SOCKET_LOGGER_ORIGIN_CLIENT_ID_PREFIX "wslogger:" ///< Client ID prefix for logger connections
#define WEB_SOCKET_LOGGER_PATH "/ws/logger"                   ///< WebSocket endpoint path
#define WEB_SOCKET_LOGGER_SEND_TIMEOUT_MS 1000                ///< Longest wait for one client to take a packet
#define WEB_SOCKET_LOGGER_QUEUE_LENGTH 1024                   ///< Packets that can wait for the clients: 10 s of a frame's copies, 80 KB of PSRAM
#define WEB_SOCKET_LOGGER_QUEUE_LENGTH_NO_PSRAM 128           ///< ... on a board without PSRAM: 1.3 s, 10 KB
#define WEB_SOCKET_LOGGER_TASK_STACK 4096                     ///< Stack of the task that sends to the clients
#define WEB_SOCKET_LOGGER_TASK_PRIORITY 5                     ///< As the other tasks that send to web clients
#define WEB_SOCKET_LOGGER_CLIENTS_PATH "/rest/wslogger/clients" ///< REST endpoint listing the connected clients
#define WEB_SOCKET_LOGGER_TOKEN_PATH "/rest/wslogger/token"   ///< REST endpoint of the logger token (administrators)
#define WEB_SOCKET_LOGGER_CLIENT_PARAM "client"               ///< Query parameter a client can name itself with
#define WEB_SOCKET_LOGGER_QUERY_MAX 640                       ///< Longest query of a connection request (name and token)
#define WEB_SOCKET_LOGGER_TOKEN_MAX 384                       ///< Longest token in it
#define WEB_SOCKET_LOGGER_CLIENT_NAME_MAX 32                  ///< Longest client name kept
#define WEB_SOCKET_LOGGER_USER_AGENT_MAX 160                  ///< Longest User-Agent kept per client

/// What the logger knows about one connected client
struct WSLoggerClient
{
    String address;           ///< Remote IP address
    uint16_t port = 0;        ///< Remote TCP port
    String name;              ///< Name the client gave itself (?client=...), empty if none
    String userAgent;         ///< User-Agent of the connection request, empty if none
    String user;              ///< User whose access token the client connected with, empty if none
    String token;             ///< That access token - checked again when the users change (never reported)
    bool byLoggerToken = false; ///< Connected with the logger token
    uint32_t connectedAt = 0; ///< millis() when the connection was opened
    uint32_t packets = 0;     ///< Radio packets sent to the client
    uint64_t bytes = 0;       ///< Payload bytes of these packets
};

/// WebSocket logger for streaming CC1101 packets to connected clients
class WSLogger
{
public:
    WSLogger(ESP32SvelteKit *sveltekit);

    /// Initialize WebSocket handler and settings
    void begin();

    /// Generate client ID for WebSocket connection
    String clientId(PsychicWebSocketClient *client);

    /**
     * @brief Log CC1101 packet to all connected WebSocket clients
     *
     * Called from the packet reception task for every packet. It only puts the packet into a
     * queue and never waits: a task of its own sends to the clients. (Sending from the reception
     * task made it wait for the network - 17 to 440 ms now and then, measured -, and the copies of
     * a frame that came in meanwhile were lost.) If the clients do not take the packets as fast as
     * they come, the queue fills up and further packets are left out for the clients, counted and
     * reported in the log - the reception is not affected.
     */
    void logPacket(cc1101_packet_t *packet);

    /**
     * @brief Write the connected clients to JSON
     *
     * root: { enabled, clients: [ { id, address, port, name?, userAgent?, connectedMs, packets, bytes } ] }
     * connectedMs is the age of the connection, so it needs no clock.
     */
    void clientsToJson(JsonObject &root);

    /// Packets that were not sent to the clients since the start, because they did not keep up
    uint32_t leftOut() const { return _leftOut; }

private:
    static constexpr const char *TAG = "WSLogger"; ///< Log tag for WebSocket logger

    ESP32SvelteKit *_sveltekit;         ///< Framework instance (security settings)
    SecurityManager *_securityManager;  ///< Security manager for connection filtering
    PsychicHttpServer *_server;         ///< HTTP server instance
    PsychicWebSocketHandler _webSocket; ///< WebSocket handler
    WSLoggerSettingsService _settings;  ///< Logger settings service
    std::vector<int> _droppedSockets;   ///< Clients being disconnected after a failed send (sending task only)
    String _loggerTokenInUse;           ///< The logger token the connected clients were admitted with (guarded by _clientsMutex)

    QueueHandle_t _queue = nullptr;             ///< Packets on their way to the clients
    TaskHandle_t _sendTaskHandle = nullptr;     ///< The task that sends them
    std::atomic<uint32_t> _clientCount{0};      ///< Connected clients - nothing is queued for nobody
    std::atomic<uint32_t> _leftOut{0};          ///< Packets not queued because the queue was full
    uint32_t _leftOutReported = 0;              ///< ... of which the log has been told (sending task only)

    SemaphoreHandle_t _clientsMutex;              ///< Guards _clients and _pendingClients (HTTP and reception task)
    std::map<int, WSLoggerClient> _clients;        ///< Connected clients by socket
    std::map<int, WSLoggerClient> _pendingClients; ///< Name / User-Agent of accepted requests, until the socket opens

    /// Send client ID to newly connected client
    void transmitId(PsychicWebSocketClient *client);

    /// Task: takes the packets from the queue and sends them
    void _sendTask();
    static void _sendTaskImpl(void *_this) { static_cast<WSLogger *>(_this)->_sendTask(); }

    /// Send one packet to every connected client. A client that does not take it within
    /// WEB_SOCKET_LOGGER_SEND_TIMEOUT_MS is disconnected.
    void _send(cc1101_packet_t *packet);

    /**
     * @brief Decide about a connection request and remember who it is
     *
     * Admitted: a client with the access token of a signed-in user, or with the logger token.
     * Name, User-Agent and how the client identified itself are kept for its socket.
     */
    bool _admit(PsychicRequest *request);

    /// Close every connected client (the logger was switched off)
    void _closeAll();

    /// Close the clients that could not connect any more: an access token that has ended, a
    /// logger token that was replaced or revoked
    void _closeClientsNoLongerAdmitted();

    /// Value of a query parameter of a connection request, empty if it is not there
    static String _queryValue(const char *query, const char *key, size_t max);

    /// A client name as given in the query: printable ASCII only, shortened
    static String _cleanName(const String &raw);
};
