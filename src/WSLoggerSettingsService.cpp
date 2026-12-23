/// @file WSLoggerSettingsService.cpp
/// @brief Implementation of WebSocket logger settings service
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

#include <WSLoggerSettingsService.h>

WSLoggerSettingsService::WSLoggerSettingsService(ESP32SvelteKit *sveltekit) : _httpEndpoint(WSLoggerSettings::read,
                                                                                            WSLoggerSettings::update,
                                                                                            this,
                                                                                            sveltekit->getServer(),
                                                                                            WSLOGGER_SETTINGS_PATH,
                                                                                            sveltekit->getSecurityManager(),
                                                                                            AuthenticationPredicates::IS_ADMIN,
                                                                                            // Read by the Packet Visualizer of every signed-in user
                                                                                            AuthenticationPredicates::IS_AUTHENTICATED),
                                                                              _fsPersistence(WSLoggerSettings::readStored,
                                                                                             WSLoggerSettings::updateStored,
                                                                                             this,
                                                                                             sveltekit->getFS(),
                                                                                             WSLOGGER_SETTINGS_FILE)
{
}

String WSLoggerSettingsService::renewAccessToken(bool revoke)
{
    String token;
    if (!revoke)
    {
        // 128 random bits as 32 hex digits. The radio is on whenever this runs (WiFi), so
        // esp_random() gives true random numbers.
        char text[33];
        for (int i = 0; i < 4; i++)
            snprintf(text + i * 8, 9, "%08lx", (unsigned long)esp_random());
        token = text;
    }
    update([&](WSLoggerSettings &settings)
           {
               settings.accessToken = token;
               return StateUpdateResult::CHANGED; },
           "token");
    return token;
}

void WSLoggerSettingsService::begin()
{
    _httpEndpoint.begin();
    _fsPersistence.readFromFS();
}