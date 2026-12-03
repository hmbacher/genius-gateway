/**
 * @file AlarmPublishingSettingsService.h
 * @brief Settings service for the gateway's simple alarm-publishing feature.
 *
 * @copyright Copyright (c) 2024-2026 Genius Gateway Project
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

#pragma once

#include <HttpEndpoint.h>
#include <FSPersistence.h>
#include <MqttTopic.h>
#include <SettingValue.h>
#include <ESP32SvelteKit.h>

#define ALARM_PUBLISHING_SETTINGS_FILE "/config/alarm-publishing.json" ///< Configuration file path
#define ALARM_PUBLISHING_SETTINGS_PATH "/rest/alarm-publishing"        ///< REST API service endpoint path

#define DEFAULT_ALARM_PUBLISHING_TOPIC "smarthome/genius-gateway/alarm" ///< Default alarm MQTT topic
#define DEFAULT_FAULT_PUBLISHING_TOPIC "smarthome/genius-gateway/fault" ///< Default fault (device status) MQTT topic

/// Simple alarm-publishing settings data model
class AlarmPublishingSettings
{
public:
    AlarmPublishingSettings()
        : alarmEnabled(false),
          alarmTopic(DEFAULT_ALARM_PUBLISHING_TOPIC),
          faultEnabled(false),
          faultTopic(DEFAULT_FAULT_PUBLISHING_TOPIC),
          treeEnabled(false),
          treeBaseTopic("")
    {
    }

    boolean alarmEnabled; ///< Enable simple alarm publishing over MQTT
    String alarmTopic;    ///< MQTT topic for alarm state
    boolean faultEnabled; ///< Enable simple fault (battery low, device faults) publishing over MQTT
    String faultTopic;    ///< MQTT topic for the fault summary
    boolean treeEnabled;  ///< Enable the MQTT value tree (one retained topic per value, plain text)
    String treeBaseTopic; ///< Root topic of the value tree; empty = "genius-gateway/<mac>"

    static void read(AlarmPublishingSettings &settings, JsonObject &root)
    {
        root["alarmEnabled"] = settings.alarmEnabled;
        root["alarmTopic"] = settings.alarmTopic;
        root["faultEnabled"] = settings.faultEnabled;
        root["faultTopic"] = settings.faultTopic;
        root["treeEnabled"] = settings.treeEnabled;
        root["treeBaseTopic"] = settings.treeBaseTopic;

        ESP_LOGV(AlarmPublishingSettings::TAG, "Alarm publishing settings read.");
    }

    static StateUpdateResult update(JsonObject &root, AlarmPublishingSettings &settings, const String &originId)
    {
        // The topics are checked before anything is applied: an update with an invalid topic changes
        // nothing (HTTP: 400) - a wildcard topic would cost the MQTT connection. From the settings file
        // a topic that fails is replaced by its default; the other settings are kept.
        const bool fromFile = MqttTopic::fromSettingsFile(originId);
        struct TopicField
        {
            const char *key;
            const char *fallback;
            bool emptyAllowed;
        };
        static const TopicField topics[] = {{"alarmTopic", DEFAULT_ALARM_PUBLISHING_TOPIC, false},
                                            {"faultTopic", DEFAULT_FAULT_PUBLISHING_TOPIC, false},
                                            {"treeBaseTopic", "", true}}; // empty: "genius-gateway/<mac>"
        for (const TopicField &field : topics)
        {
            if (!root[field.key].is<String>())
                continue;
            const String value = root[field.key].as<String>();
            if ((field.emptyAllowed && value.isEmpty()) || MqttTopic::isPublishPath(value))
                continue;
            if (!fromFile)
            {
                ESP_LOGW(AlarmPublishingSettings::TAG, "Invalid MQTT topic for %s refused: '%s'", field.key, value.c_str());
                return StateUpdateResult::ERROR;
            }
            ESP_LOGW(AlarmPublishingSettings::TAG, "Stored MQTT topic for %s is invalid ('%s') - its default is used.",
                     field.key, value.c_str());
            root[field.key] = field.fallback;
        }

        bool changed = false;

        if (root["alarmEnabled"].is<bool>())
        {
            bool newSetting = root["alarmEnabled"];
            if (settings.alarmEnabled != newSetting)
            {
                settings.alarmEnabled = newSetting;
                changed = true;
            }
        }

        if (root["alarmTopic"].is<String>())
        {
            String newSetting = root["alarmTopic"];
            if (settings.alarmTopic != newSetting)
            {
                settings.alarmTopic = newSetting;
                changed = true;
            }
        }

        if (root["faultEnabled"].is<bool>())
        {
            bool newSetting = root["faultEnabled"];
            if (settings.faultEnabled != newSetting)
            {
                settings.faultEnabled = newSetting;
                changed = true;
            }
        }

        if (root["faultTopic"].is<String>())
        {
            String newSetting = root["faultTopic"];
            if (settings.faultTopic != newSetting)
            {
                settings.faultTopic = newSetting;
                changed = true;
            }
        }

        if (root["treeEnabled"].is<bool>())
        {
            bool newSetting = root["treeEnabled"];
            if (settings.treeEnabled != newSetting)
            {
                settings.treeEnabled = newSetting;
                changed = true;
            }
        }

        if (root["treeBaseTopic"].is<String>())
        {
            String newSetting = root["treeBaseTopic"];
            if (settings.treeBaseTopic != newSetting)
            {
                settings.treeBaseTopic = newSetting;
                changed = true;
            }
        }

        if (changed)
            ESP_LOGV(AlarmPublishingSettings::TAG, "Alarm publishing settings updated.");

        return changed ? StateUpdateResult::CHANGED : StateUpdateResult::UNCHANGED;
    }

private:
    static constexpr const char *TAG = "AlarmPublishing"; ///< Logging tag
};

/// Service for the gateway's simple alarm-publishing feature
class AlarmPublishingSettingsService : public StatefulService<AlarmPublishingSettings>
{
public:
    AlarmPublishingSettingsService(ESP32SvelteKit *sveltekit);

    /// Initialize the alarm-publishing settings service
    void begin();

    /// Get a copy of the current settings
    AlarmPublishingSettings getSettingsCopy() const
    {
        return _state;
    }

private:
    static constexpr const char *TAG = "AlarmPublishingSvc"; ///< Logging tag

    HttpEndpoint<AlarmPublishingSettings> _httpEndpoint;   ///< REST API endpoint handler
    FSPersistence<AlarmPublishingSettings> _fsPersistence; ///< File system persistence handler
};
