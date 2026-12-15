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
    : _httpEndpoint(HASettings::read,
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
