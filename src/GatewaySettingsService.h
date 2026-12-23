/**
 * @file GatewaySettingsService.h
 * @brief Gateway settings service for managing gateway configuration options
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

#ifndef GatewaySettingsService_h
#define GatewaySettingsService_h

#include <FSPersistence.h>
#include <HttpEndpoint.h>
#include <EventEndpoint.h>
#include <JsonUtils.h>
#include <SecurityManager.h>
#include <PsychicHttp.h>
#include <ESP32SvelteKit.h>
#include <Utils.hpp>

#define GATEWAY_SETTINGS_FILE "/config/gateway-settings.json"  ///< Configuration file path
#define GATEWAY_SETTINGS_SERVICE_PATH "/rest/gateway-settings" ///< REST API service endpoint path
#define GATEWAY_SETTINGS_EVENT "gateway-settings" ///< WebSocket event name for settings synchronization

#define GATEWAY_SETTINGS_STR_ALERT_ON_UNKNOWN_DETECTORS "alert_on_unknown_detectors"                             ///< JSON key for unknown detector alerts
#define GATEWAY_SETTINGS_DEFAULT_ALERT_ON_UNKNOWN_DETECTORS true                                                 ///< Default setting for unknown detector alerts

/// Gateway settings data model class
class GatewaySettings
{

public:
    bool alertOnUnknownDetectors = GATEWAY_SETTINGS_DEFAULT_ALERT_ON_UNKNOWN_DETECTORS;                           ///< Alert when unknown detectors are discovered

    static void read(GatewaySettings &gwSettings, JsonObject &root)
    {
        root[GATEWAY_SETTINGS_STR_ALERT_ON_UNKNOWN_DETECTORS] = gwSettings.alertOnUnknownDetectors;

        ESP_LOGV(GatewaySettings::TAG, "Gateway settings read.");
    }

    static StateUpdateResult update(JsonObject &root, GatewaySettings &gwSettings, const String &originId)
    {
        // A field that is left out keeps its value (up to v1.6.2 it fell back to its default, so a POST of
        // one setting switched the others on again). Loading the file starts from the defaults anyway.
        // The three settings that had the gateway add alarm lines from radio packets are gone: every
        // line that is heard is listed, and none becomes one of the gateway without being adopted.
        // Their keys in an older file or request are ignored.
        bool updated = false;
        bool newBoolValue;

        /* alert_on_unknown_detectors */
        newBoolValue = root[GATEWAY_SETTINGS_STR_ALERT_ON_UNKNOWN_DETECTORS] | gwSettings.alertOnUnknownDetectors;
        if (gwSettings.alertOnUnknownDetectors != newBoolValue)
        {
            gwSettings.alertOnUnknownDetectors = newBoolValue;
            updated |= true;
        }

        if (updated)
        {
            ESP_LOGV(GatewaySettings::TAG, "Gateway settings updated.");
            return StateUpdateResult::CHANGED;
        }

        return StateUpdateResult::UNCHANGED;
    }

private:
    static constexpr const char *TAG = "GatewaySettings"; ///< Logging tag
};

/// Service for managing gateway configuration settings
class GatewaySettingsService : public StatefulService<GatewaySettings>
{
public:
    GatewaySettingsService(ESP32SvelteKit *sveltekit);

    /// Initialize the gateway settings service
    void begin();

    /// Check if alerts on unknown detectors are enabled
    bool isAlertOnUnknownDetectorsEnabled()
    {
        beginTransaction();
        bool val = _state.alertOnUnknownDetectors;
        endTransaction();
        return val;
    }

private:
    HttpEndpoint<GatewaySettings> _httpEndpoint;   ///< REST API endpoint handler
    EventEndpoint<GatewaySettings> _eventEndpoint; ///< WebSocket event endpoint for real-time synchronization
    FSPersistence<GatewaySettings> _fsPersistence; ///< File system persistence handler
};

#endif // GatewaySettingsService_h