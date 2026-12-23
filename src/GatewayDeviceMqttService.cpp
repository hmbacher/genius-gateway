/**
 * @file GatewayDeviceMqttService.cpp
 * @brief Implementation of Gateway Device MQTT service (app-specific entities)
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

#include <GatewayDeviceMqttService.h>

GatewayDeviceMqttService::GatewayDeviceMqttService(HAService *haService,
                                                   GatewaySettingsService *gatewaySettingsService)
    : _switchPublisher(gatewaySettingsService, haService, "gateway"),
      _radioSensor(haService, "radio",
                   [this](JsonObject &state)
                   {
                       // Without a source nothing is known - and nothing unknown is called listening
                       state["radio"] = _radioStateSource ? _radioStateSource() : RADIO_NOT_READY;
                   })
{
}

void GatewayDeviceMqttService::begin()
{
    _switchPublisher
        .addSwitch(
            "alert_unknown", "Alert on Unknown Detectors",
            [](const GatewaySettings &s) { return s.alertOnUnknownDetectors; },
            [](GatewaySettings &s, bool v) { s.alertOnUnknownDetectors = v; },
            "mdi:toggle-switch-off-outline", HACategory::Config)
        // Up to v1.7.0 three switches had the gateway add alarm lines from radio packets. They are
        // gone (a line has to be adopted), and so are their entities in Home Assistant.
        .retire("line_commissioning")
        .retire("line_alarm")
        .retire("line_test");

    _switchPublisher.begin();

    // An enum: Home Assistant then offers the states in automations ("Radio" changed to "off")
    _radioSensor.addSensor("sensor", "radio", "Radio", "mdi:radio-tower", HACategory::Diagnostic,
                           [](JsonObject &c)
                           {
                               c["value_template"] = "{{value_json.radio}}";
                               c["device_class"] = "enum";
                               JsonArray options = c["options"].to<JsonArray>();
                               options.add(RADIO_LISTENING);
                               options.add(RADIO_OFF);
                               options.add(RADIO_NOT_READY);
                           });
    _radioSensor.begin();
}
