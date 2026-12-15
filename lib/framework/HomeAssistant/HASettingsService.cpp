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

#include <HomeAssistant/HASettingsService.h>

HASettingsService::HASettingsService(PsychicHttpServer *server,
                                     FS *fs,
                                     SecurityManager *securityManager,
                                     HAService *haService)
    : _server(server),
      _securityManager(securityManager),
      _httpEndpoint(HASettings::read,
                    HASettings::update,
                    this,
                    server,
                    HA_SETTINGS_SERVICE_PATH,
                    securityManager,
                    AuthenticationPredicates::IS_ADMIN),
      _fsPersistence(HASettings::read,
                     HASettings::update,
                     this,
                     fs,
                     HA_SETTINGS_FILE),
      _haService(haService)
{
    addUpdateHandler([this](const String &originId)
                     { _applyToHAService(); },
                     false);
}

void HASettingsService::begin()
{
    _httpEndpoint.begin();

    // The sub-devices another device publishes to Home Assistant as well
    _server->on(HA_CONFLICTS_SERVICE_PATH,
                HTTP_GET,
                _securityManager->wrapRequest(
                    [this](PsychicRequest *request) -> esp_err_t
                    {
                        PsychicJsonResponse response(request, false);
                        JsonObject root = response.getRoot().to<JsonObject>();
                        root["unseen"] = _haService->subDeviceConflictsUnseen();
                        JsonArray conflicts = root["conflicts"].to<JsonArray>();
                        for (const HAService::SubDeviceConflict &conflict : _haService->subDeviceConflicts())
                        {
                            JsonObject entry = conflicts.add<JsonObject>();
                            entry["id"] = conflict.id;
                            entry["name"] = conflict.name;
                            entry["area"] = conflict.area;
                            entry["other"] = conflict.other;
                            entry["seconds"] = conflict.seconds;
                        }
                        return response.send();
                    },
                    AuthenticationPredicates::IS_ADMIN));
    _server->on(HA_CONFLICTS_ACK_SERVICE_PATH,
                HTTP_POST,
                _securityManager->wrapRequest(
                    [this](PsychicRequest *request) -> esp_err_t
                    {
                        _haService->acknowledgeSubDeviceConflicts();
                        return request->reply(200, "application/json", "{\"success\":true}");
                    },
                    AuthenticationPredicates::IS_ADMIN));

    // Out of a conflict: this device gets ids of its own for its sub-devices. Their entries under
    // the shared ids are cleared as far as they are its own, and Home Assistant creates them anew.
    _server->on(HA_CONFLICTS_SEPARATE_SERVICE_PATH,
                HTTP_POST,
                _securityManager->wrapRequest(
                    [this](PsychicRequest *request) -> esp_err_t
                    {
                        update([](HASettings &settings)
                               {
                                   if (settings.ownDevicesDecided && settings.ownDevices)
                                       return StateUpdateResult::UNCHANGED;
                                   settings.ownDevices = true;
                                   settings.ownDevicesDecided = true;
                                   return StateUpdateResult::CHANGED; },
                               "separate");
                        return request->reply(200, "application/json", "{\"success\":true}");
                    },
                    AuthenticationPredicates::IS_ADMIN));

    // The form of the sub-device ids, settled by what the broker holds: kept like a setting.
    // Nothing is published for it - the publish task is at it.
    if (_haService != nullptr)
        _haService->onSubDeviceIdsDecided([this](bool own)
                                      {
                                          updateWithoutPropagation([own](HASettings &settings)
                                                                   {
                                                                       settings.ownDevices = own;
                                                                       settings.ownDevicesDecided = true;
                                                                       return StateUpdateResult::CHANGED; },
                                                                   "broker");
                                          _applied.ownDevices = own;
                                          _applied.ownDevicesDecided = true;
                                          _fsPersistence.writeToFS(); });

    _fsPersistence.readFromFS();
    _applyToHAService();
}

void HASettingsService::_applyToHAService()
{
    if (_haService == nullptr)
        return;

    bool wasReady = _haService->isReady();

    // The rename option appears in none of the discovery configs published from here. If
    // it is the only setting that changed, the sub-device owners that act on it publish
    // what they need (see the class description). Sending everything from here first
    // would only keep them waiting - and send their devices as the old setting had them.
    const bool onlyRenameOptionChanged = _hasApplied &&
                                         _state.renameEntityIds != _applied.renameEntityIds &&
                                         _state.ownDevices == _applied.ownDevices &&
                                         _state.ownDevicesDecided == _applied.ownDevicesDecided &&
                                         _state.enabled == _applied.enabled &&
                                         _state.discoveryPrefix == _applied.discoveryPrefix &&
                                         _state.deviceName == _applied.deviceName &&
                                         _state.manufacturer == _applied.manufacturer &&
                                         _state.model == _applied.model;
    const bool prefixChanged = _hasApplied && _state.discoveryPrefix != _applied.discoveryPrefix;
    _applied = _state;
    _hasApplied = true;

    if (wasReady && prefixChanged)
    {
        // Clear what was published under the old prefix while it still applies: the configs and the
        // states below it. Left there, Home Assistant would keep the device, its entities reading a
        // tree that is no longer written, and the topics would stay on the broker for good. The new
        // prefix gets everything from the publish further down.
        HAService::Lock guard(_haService);
        _haService->unpublishAll();
    }

    // Empty device_name falls back to APP_NAME (compile-time firmware name)
    String name = _state.deviceName.isEmpty() ? String(APP_NAME) : _state.deviceName;

    {
        // One step for publishAll(), which may be running in its own task: it sees
        // either the old settings or the new ones, not a mix.
        HAService::Lock guard(_haService);
        _haService->setDeviceName(name);
        _haService->setManufacturer(_state.manufacturer);
        _haService->setModel(_state.model);
        _haService->setDiscoveryPrefix(_state.discoveryPrefix);
        _haService->setRenameEntityIds(_state.renameEntityIds);
    }

    if (wasReady && !_state.enabled)
    {
        // Remove from HA before disabling - must happen while MQTT is still connected.
        // The lock keeps a publishAll() that is running in the publish task from sending
        // anything between the removal and the switch-off.
        HAService::Lock guard(_haService);
        _haService->unpublishAll();
        _haService->setEnabled(false);
    }
    else
    {
        _haService->setEnabled(_state.enabled);
    }

    // After what was removed above went with the ids it was published under. A change takes
    // effect with the publish requested below; while the integration is off or MQTT is not
    // connected it is caught up on later (HAService records the form the broker holds).
    if (_state.ownDevicesDecided)
        _haService->setOwnSubDeviceIds(_state.ownDevices);
    else
        _haService->setSubDeviceIdsUndecided();

    ESP_LOGI(TAG, "Applied HA settings (enabled=%d, prefix=%s, device=%s)",
             _state.enabled,
             _state.discoveryPrefix.c_str(),
             name.c_str());

    // Republish on settings change if MQTT is connected. Handed to the publish task:
    // this usually runs in an HTTP request, which a full publish would hold up for
    // seconds.
    if (_haService->isReady() && !onlyRenameOptionChanged)
    {
        _haService->requestPublishAll();
    }
}
