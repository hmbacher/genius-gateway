#pragma once

/**
 *   ESP32 SvelteKit
 *
 *   A simple, secure and extensible framework for IoT projects for ESP32 platforms
 *   with responsive Sveltekit front-end built with TailwindCSS and DaisyUI.
 *   https://github.com/theelims/ESP32-sveltekit
 *
 *   Copyright (C) 2025 theelims
 *   Copyright (C) 2026 hmbacher
 *
 *   All Rights Reserved. This software may be modified and distributed under
 *   the terms of the LGPL v3 license. See the LICENSE file for details.
 **/

#include <HttpEndpoint.h>
#include <FSPersistence.h>
#include <HomeAssistant/HAService.h>
#include <MqttTopic.h>
#include <SettingValue.h>

#ifndef FACTORY_HA_ENABLED
#define FACTORY_HA_ENABLED false
#endif

#ifndef FACTORY_HA_DISCOVERY_PREFIX
#define FACTORY_HA_DISCOVERY_PREFIX "homeassistant/"
#endif

#ifndef FACTORY_HA_DEVICE_NAME
#define FACTORY_HA_DEVICE_NAME ""
#endif

#ifndef FACTORY_HA_MANUFACTURER
#define FACTORY_HA_MANUFACTURER ""
#endif

#ifndef FACTORY_HA_MODEL
#define FACTORY_HA_MODEL ""
#endif

#ifndef FACTORY_HA_RENAME_ENTITY_IDS
#define FACTORY_HA_RENAME_ENTITY_IDS false
#endif

#ifndef FACTORY_HA_OWN_DEVICES
#define FACTORY_HA_OWN_DEVICES false
#endif

#define HA_SETTINGS_FILE "/config/haSettings.json"
#define HA_SETTINGS_SERVICE_PATH "/rest/haSettings"
#define HA_CONFLICTS_SERVICE_PATH "/rest/haConflicts"
#define HA_CONFLICTS_ACK_SERVICE_PATH "/rest/haConflicts/acknowledge"

class HASettings
{
public:
    bool enabled;
    String discoveryPrefix;
    String deviceName;
    String manufacturer;
    String model;
    bool renameEntityIds;
    bool ownDevices; ///< The sub-devices have ids of their own in Home Assistant (HAService::setOwnSubDeviceIds)

    static void read(HASettings &settings, JsonObject &root)
    {
        root["enabled"] = settings.enabled;
        root["discovery_prefix"] = settings.discoveryPrefix;
        root["device_name"] = settings.deviceName;
        root["manufacturer"] = settings.manufacturer;
        root["model"] = settings.model;
        root["rename_entity_ids"] = settings.renameEntityIds;
        root["own_devices"] = settings.ownDevices;
    }

    static StateUpdateResult update(JsonObject &root, HASettings &settings, const String &originId)
    {
        // Checked before anything is applied: a prefix with a wildcard would cost the MQTT connection
        // (see MqttTopic.h). From the settings file an invalid prefix is replaced by the default.
        if (root["discovery_prefix"].is<String>() && !MqttTopic::isDiscoveryPrefix(root["discovery_prefix"].as<String>()))
        {
            if (!MqttTopic::fromSettingsFile(originId))
                return StateUpdateResult::ERROR;
            root["discovery_prefix"] = FACTORY_HA_DISCOVERY_PREFIX;
        }

        settings.enabled = root["enabled"] | FACTORY_HA_ENABLED;
        settings.discoveryPrefix = root["discovery_prefix"] | FACTORY_HA_DISCOVERY_PREFIX;
        settings.deviceName = root["device_name"] | SettingValue::format(FACTORY_HA_DEVICE_NAME);
        settings.manufacturer = root["manufacturer"] | FACTORY_HA_MANUFACTURER;
        settings.model = root["model"] | FACTORY_HA_MODEL;
        settings.renameEntityIds = root["rename_entity_ids"] | FACTORY_HA_RENAME_ENTITY_IDS;
        settings.ownDevices = root["own_devices"] | FACTORY_HA_OWN_DEVICES;

        if (!settings.discoveryPrefix.endsWith("/"))
        {
            settings.discoveryPrefix += "/";
        }
        return StateUpdateResult::CHANGED;
    }
};

/**
 * @brief Home Assistant settings service
 *
 * Persists user-facing HA configuration (enabled, discovery prefix, device
 * identity) and bridges it to the framework HAService. On every settings
 * change the new values are pushed into HAService and - if MQTT is connected
 * - a full republish is triggered so HA discovery picks up the change. The
 * republish runs in the publish task of HAService, not in the task that
 * changed the settings (usually an HTTP request).
 *
 * rename_entity_ids (opt-in) lets the entity IDs of sub-devices follow their
 * user-defined label (see HAService::setRenameEntityIds). The flag is only
 * passed on; sub-device owners that act on it add their own update handler to
 * this service, which runs after the values were pushed into HAService. They
 * also republish their devices themselves: a change of this flag alone does
 * not trigger the full republish.
 *
 * An empty device_name falls back to APP_NAME so that the field can be left
 * blank in the UI to use the firmware's compile-time name.
 *
 * own_devices (opt-in) gives the sub-devices ids of their own in Home Assistant, for
 * installations in which another device publishes the same sub-devices (see
 * HAService::setOwnSubDeviceIds). GET /rest/haConflicts lists the sub-devices another
 * device was seen to publish as well, POST /rest/haConflicts/acknowledge marks them as seen.
 */
class HASettingsService : public StatefulService<HASettings>
{
public:
    static constexpr const char *TAG = "HASettings";

    HASettingsService(PsychicHttpServer *server,
                      FS *fs,
                      SecurityManager *securityManager,
                      HAService *haService);

    void begin();

private:
    PsychicHttpServer *_server;
    SecurityManager *_securityManager;
    HttpEndpoint<HASettings> _httpEndpoint;
    FSPersistence<HASettings> _fsPersistence;
    HAService *_haService;
    HASettings _applied;      ///< Settings as last pushed into HAService (valid if _hasApplied)
    bool _hasApplied = false; ///< false until the settings were applied for the first time

    void _applyToHAService();
};
