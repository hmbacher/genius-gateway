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

#include <HomeAssistant/HAService.h>
#include <HomeAssistant/HADevice.h>
#include <HomeAssistant/HAUtils.h>
#include <ESPFS.h>

HAService::HAService(PsychicMqttClient *mqttClient)
    : _mqttClient(mqttClient),
      _deviceName(APP_NAME),
      _manufacturer(""),
      _model(""),
      _discoveryPrefix(HA_DEFAULT_DISCOVERY_PREFIX),
      _enabled(false),
      _renameEntityIds(false),
      _publishTaskHandle(nullptr),
      _sweepMutex(xSemaphoreCreateMutex()),
      _registryMutex(xSemaphoreCreateRecursiveMutex()),
      _topicMutex(xSemaphoreCreateMutex()),
      _nextSubscriptionId(1)
{
    _idSuffix = std::string("-") + SettingValue::getUniqueId().c_str();
    // Topic identity is derived from the compile-time firmware name, never from
    // the user-editable display name. Renaming the device in the UI therefore
    // leaves both the MQTT topics and HA's device registry entry untouched.
    _deviceId = HAUtils::slugify(APP_NAME, '-', false) + "-" + SettingValue::getUniqueId();
    _updateLegacyTopicIdentity();
}

// Defined here (not =default in the header) so that the unique_ptr<HADevice>
// member can see the complete HADevice type at destruction time.
HAService::~HAService() = default;

void HAService::begin()
{
    if (_publishTaskHandle != nullptr)
    {
        ESP_LOGW(TAG, "begin() called twice - ignoring");
        return;
    }

    _loadMainUniqueIdState();
    {
        Lock guard(this);
        _ensureMessageCallback();
    }

    BaseType_t ok = xTaskCreate(
        _publishTaskImpl,
        "ha_publish",
        6144,
        this,
        1,
        &_publishTaskHandle);

    if (ok != pdPASS || _publishTaskHandle == nullptr)
    {
        ESP_LOGE(TAG, "Failed to create HA publish task");
        return;
    }

    if (_mqttClient != nullptr)
    {
        _mqttClient->onConnect([this](bool /*sessionPresent*/)
                               {
                                   if (_publishTaskHandle != nullptr)
                                   {
                                       _publishRequested = true;
                                       xTaskNotifyGive(_publishTaskHandle);
                                   } });
    }

    ESP_LOGI(TAG, "HA publish task started, listening for MQTT connect notifications");
}

void HAService::_publishTaskImpl(void *param)
{
    static_cast<HAService *>(param)->_publishTask();
}

void HAService::_publishTask()
{
    bool requested = false;
    while (true)
    {
        if (!requested)
            ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        // Woken for a publish, or only to look for leftovers (requestLeftoverSweep())
        if (_publishRequested.exchange(false))
        {
            ESP_LOGI(TAG, "Publish requested (MQTT connect or settings change) - invoking publishAll()");
            publishAll();
        }
        requested = _sweepLeftovers();
    }
}

// ============================================================================
// Leftovers of sub-devices
// ============================================================================

#define HA_SWEEP_FIND_IDS_MS 5000    ///< The broker gets this long to deliver what it retains
#define HA_SWEEP_FIND_TOPICS_MS 3000 ///< ... and this long for the topics of the leftovers
#define HA_SWEEP_MAX_IDS 300         ///< Names noted in the first step (bounds the memory)
#define HA_SWEEP_MAX_LEFTOVERS 20    ///< Leftovers cleared per run; the next connect takes the rest
#define HA_SWEEP_MAX_TOPICS 400      ///< Topics cleared per run

void HAService::enableLeftoverSweep(const String &idPrefix, LeftoverGuard mayClear)
{
    Lock guard(this);
    _sweepIdPrefix = idPrefix;
    _sweepGuard = std::move(mayClear);
    _ensureMessageCallback();
}

void HAService::_ensureMessageCallback()
{
    if (_sweepRegistered || _mqttClient == nullptr)
        return;
    _sweepRegistered = true;
    _mqttClient->onMessage([this](char *topic, char *payload, int retain, int qos, bool dup)
                           {
                               if (topic == nullptr || payload == nullptr)
                                   return;
                               _watchOnMessage(topic, payload);
                               _probeOnMessage(topic);
                               _sweepOnMessage(topic, payload, retain); });
}

std::string HAService::_subIdOfNode(const std::string &node) const
{
    if (node.size() > _idSuffix.size() && node.compare(node.size() - _idSuffix.size(), _idSuffix.size(), _idSuffix) == 0)
        return node.substr(0, node.size() - _idSuffix.size());
    return node;
}

void HAService::_sweepOnMessage(const char *topic, const char *payload, int retain)
{
    // MQTT task: every message the device receives passes here. All but the retained ones of a
    // running sweep leave at once - what the device publishes itself comes back without the flag.
    const SweepPhase phase = _sweepPhase.load();
    if (phase == SweepPhase::IDLE || !retain || topic == nullptr || payload == nullptr || payload[0] == '\0')
        return;

    xSemaphoreTake(_sweepMutex, portMAX_DELAY);
    const size_t baseLength = _sweepBase.size();
    if (baseLength != 0 && strncmp(topic, _sweepBase.c_str(), baseLength) == 0)
    {
        // {base}/{sub-device id}/...
        const char *id = topic + baseLength;
        const char *end = strchr(id, '/');
        if (end != nullptr && end != id)
        {
            const std::string name(id, end - id);
            if (phase == SweepPhase::FIND_IDS)
            {
                // The entities of the main device have their topics on this level as well
                if (name.rfind(_sweepNamePrefix, 0) == 0 && _sweepIds.size() < HA_SWEEP_MAX_IDS)
                    _sweepIds.insert(name);
            }
            else if (_sweepIds.count(name) != 0 && _sweepTopics.size() < HA_SWEEP_MAX_TOPICS)
            {
                _sweepTopics.emplace_back(topic);
            }
        }
    }
    else if (phase == SweepPhase::FIND_TOPICS && !_sweepConfigPrefix.empty() &&
             strncmp(topic, _sweepConfigPrefix.c_str(), _sweepConfigPrefix.size()) == 0)
    {
        // {prefix}{component}/{sub-device id}/{object id}/config
        const char *component = topic + _sweepConfigPrefix.size();
        const char *id = strchr(component, '/');
        const char *object = id != nullptr ? strchr(id + 1, '/') : nullptr;
        if (object != nullptr && strcmp(strrchr(topic, '/'), "/config") == 0)
        {
            // The node is the id of the sub-device, or its own id in Home Assistant
            const std::string name = _subIdOfNode(std::string(id + 1, object - id - 1));
            // Ours only if it points to our base topic - another device may use the same id
            const std::string own = _sweepBase + name;
            const char *found = _sweepIds.count(name) != 0 ? strstr(payload, own.c_str()) : nullptr;
            if (found != nullptr && (found[own.size()] == '"' || found[own.size()] == '/') &&
                _sweepTopics.size() < HA_SWEEP_MAX_TOPICS)
                _sweepTopics.emplace_back(topic);
        }
    }
    xSemaphoreGive(_sweepMutex);
}

bool HAService::_sweepWait(uint32_t ms)
{
    return ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(ms)) != 0;
}

bool HAService::_sweepLeftovers()
{
    String idPrefix, base, discoveryPrefix;
    LeftoverGuard mayClear;
    {
        Lock guard(this);
        idPrefix = _sweepIdPrefix;
        mayClear = _sweepGuard;
        base = getBaseTopic() + "/";
        discoveryPrefix = _discoveryPrefix;
    }
    // Wildcards in a prefix would subscribe to more than the device's own topics
    if (idPrefix.isEmpty() || !isReady() || base.indexOf('#') >= 0 || base.indexOf('+') >= 0 ||
        discoveryPrefix.isEmpty() || discoveryPrefix.indexOf('#') >= 0 || discoveryPrefix.indexOf('+') >= 0)
        return false;

    // The message callback is switched off before anything is unsubscribed or published
    std::vector<String> subscribed;
    auto finish = [&]()
    {
        _sweepPhase = SweepPhase::IDLE;
        if (_mqttClient->connected())
            for (const String &filter : subscribed)
                _mqttClient->unsubscribe(filter.c_str());
        subscribed.clear();
        xSemaphoreTake(_sweepMutex, portMAX_DELAY);
        _sweepIds.clear();
        _sweepTopics.clear();
        xSemaphoreGive(_sweepMutex);
    };
    auto subscribe = [&](const String &filter)
    {
        subscribed.push_back(filter);
        return _mqttClient->subscribe(filter.c_str(), 0) != -1;
    };

    // --- 1. Which sub-devices does the broker have topics for? ---------------------------------
    xSemaphoreTake(_sweepMutex, portMAX_DELAY);
    _sweepBase = base.c_str();
    _sweepConfigPrefix = discoveryPrefix.c_str();
    _sweepNamePrefix = idPrefix.c_str();
    _sweepIds.clear();
    _sweepTopics.clear();
    xSemaphoreGive(_sweepMutex);
    _sweepPhase = SweepPhase::FIND_IDS; // before subscribing: the retained messages follow at once
    if (!subscribe(base + "+/#"))
    {
        ESP_LOGW(TAG, "Could not subscribe to look for leftovers of sub-devices");
        finish();
        return false;
    }
    const bool interrupted = _sweepWait(HA_SWEEP_FIND_IDS_MS);
    _sweepPhase = SweepPhase::IDLE;
    if (_mqttClient->connected())
        _mqttClient->unsubscribe(subscribed.back().c_str());
    subscribed.clear();
    if (interrupted || !isReady())
    {
        finish();
        return interrupted;
    }

    std::set<std::string> seen;
    xSemaphoreTake(_sweepMutex, portMAX_DELAY);
    seen.swap(_sweepIds);
    xSemaphoreGive(_sweepMutex);

    // Leftovers: named like the sub-devices that may be cleared, and not registered
    auto registered = [this](const std::string &id)
    {
        for (const auto &dev : _subDevices)
            if (dev && dev->getDeviceId() == id.c_str())
                return true;
        return false;
    };
    std::vector<std::string> candidates;
    {
        Lock guard(this);
        for (const std::string &id : seen)
            if (id.rfind(idPrefix.c_str(), 0) == 0 && !registered(id))
                candidates.push_back(id);
    }
    std::set<std::string> leftovers;
    size_t kept = 0;
    for (const std::string &id : candidates)
    {
        if (mayClear && !mayClear(String(id.c_str())))
            kept++;
        else if (leftovers.size() < HA_SWEEP_MAX_LEFTOVERS)
            leftovers.insert(id);
    }
    if (kept != 0)
        ESP_LOGW(TAG, "%u sub-devices on the broker are not known here and are left alone: their kind is not known, or its list is empty or incomplete",
                 (unsigned)kept);
    if (leftovers.empty())
    {
        finish();
        return false;
    }

    // --- 2. What does the broker retain for them? ----------------------------------------------
    xSemaphoreTake(_sweepMutex, portMAX_DELAY);
    _sweepIds = leftovers;
    xSemaphoreGive(_sweepMutex);
    _sweepPhase = SweepPhase::FIND_TOPICS;
    bool ok = true;
    for (const std::string &id : leftovers)
    {
        ok = ok && subscribe(base + id.c_str() + "/#");
        ok = ok && subscribe(discoveryPrefix + "+/" + id.c_str() + "/+/config");
        ok = ok && subscribe(discoveryPrefix + "+/" + id.c_str() + _idSuffix.c_str() + "/+/config"); // its own id
    }
    if (!ok)
        ESP_LOGW(TAG, "Could not subscribe to the topics of leftover sub-devices");
    const bool requested = ok && _sweepWait(HA_SWEEP_FIND_TOPICS_MS);
    if (!ok || requested || !isReady())
    {
        finish();
        return requested;
    }

    std::vector<std::string> topics;
    _sweepPhase = SweepPhase::IDLE;
    xSemaphoreTake(_sweepMutex, portMAX_DELAY);
    topics.swap(_sweepTopics);
    xSemaphoreGive(_sweepMutex);
    finish(); // unsubscribed: the clears do not come back

    // A sub-device registered since is no leftover any more. The registry lock keeps one from being
    // added - and published - while its old topics are cleared.
    size_t cleared = 0;
    std::set<std::string> gone;
    {
        Lock guard(this);
        for (const std::string &topic : topics)
        {
            // {base}{id}/... or {prefix}{component}/{id}/{object}/config
            std::string id;
            if (topic.compare(0, base.length(), base.c_str()) == 0)
                id = topic.substr(base.length(), topic.find('/', base.length()) - base.length());
            else
            {
                const size_t start = topic.find('/', discoveryPrefix.length()) + 1;
                id = _subIdOfNode(topic.substr(start, topic.find('/', start) - start));
            }
            if (leftovers.count(id) == 0 || registered(id) || !isReady())
                continue;
            if (_mqttClient->publish(topic.c_str(), 0, true, "", 0, false) != -1)
            {
                cleared++;
                gone.insert(id);
            }
        }
    }
    if (cleared != 0)
        ESP_LOGI(TAG, "Cleared %u retained topics of %u sub-devices that no longer exist",
                 (unsigned)cleared, (unsigned)gone.size());
    return false;
}

// ============================================================================
// Registry lock
// ============================================================================

void HAService::lock()
{
    if (_registryMutex != nullptr)
        xSemaphoreTakeRecursive(_registryMutex, portMAX_DELAY);
}

void HAService::unlock()
{
    if (_registryMutex != nullptr)
        xSemaphoreGiveRecursive(_registryMutex);
}

// ============================================================================
// Configuration
// ============================================================================

// The setters change strings that publishAll() reads in its own task.

void HAService::setDeviceName(const String &name)
{
    Lock guard(this);
    _deviceName = name;
    _updateLegacyTopicIdentity();
    _syncMainDeviceIdentity();
}

void HAService::setManufacturer(const String &manufacturer)
{
    Lock guard(this);
    _manufacturer = manufacturer;
    _syncMainDeviceIdentity();
}

void HAService::setModel(const String &model)
{
    Lock guard(this);
    _model = model;
    _syncMainDeviceIdentity();
}

void HAService::setDiscoveryPrefix(const String &prefix)
{
    Lock guard(this);
    _discoveryPrefix = prefix;
    // Ensure prefix ends with /
    if (!_discoveryPrefix.endsWith("/"))
    {
        _discoveryPrefix += "/";
    }
    // The legacy base topic embeds the prefix, so it has to follow along.
    _updateLegacyTopicIdentity();
}

void HAService::setEnabled(bool enabled)
{
    _enabled = enabled;
    ESP_LOGI(TAG, "HA integration %s", enabled ? "enabled" : "disabled");
}

void HAService::setRenameEntityIds(bool enabled)
{
    _renameEntityIds = enabled;
}

void HAService::setOwnSubDeviceIds(bool own)
{
    const bool wasDecided = _subIdsDecided.exchange(true);
    if (_subIdsOwn.exchange(own) == own && wasDecided)
        return;
    ESP_LOGI(TAG, "Sub-devices get %s in Home Assistant", own ? "ids of their own" : "the shared ids");
    if (own)
    { // nobody else publishes under ids of this device
        xSemaphoreTake(_sweepMutex, portMAX_DELAY);
        _conflicts.clear();
        xSemaphoreGive(_sweepMutex);
        _conflictsUnseen = false;
    }
}

String HAService::discoveryId(const String &deviceId) const
{
    return (deviceId != _deviceId && _subIdsOwn) ? deviceId + _idSuffix.c_str() : deviceId;
}

void HAService::setSubDeviceIdsUndecided()
{
    if (_subIdsDecided.exchange(false))
        ESP_LOGI(TAG, "Shared ids or ids of their own for the sub-devices: what the broker holds will decide");
}

// ============================================================================
// State queries
// ============================================================================

bool HAService::isReady() const
{
    return _enabled && _mqttClient != nullptr && _mqttClient->connected();
}

bool HAService::isCutOff() const
{
    if (!_enabled || isReady())
        return false;
    return !_mqttEnabledProvider || _mqttEnabledProvider();
}

String HAService::getBaseTopic() const
{
    return _discoveryPrefix + _deviceId;
}

// ============================================================================
// MQTT Discovery helpers
// ============================================================================

void HAService::addDeviceInfo(JsonDocument &doc) const
{
    JsonObject device = doc["device"].to<JsonObject>();
    device["identifiers"][0] = _deviceId;
    device["name"] = _deviceName;

    if (!_manufacturer.isEmpty())
    {
        device["manufacturer"] = _manufacturer;
    }

    if (!_model.isEmpty())
    {
        device["model"] = _model;
    }

    String swVersion = String(APP_VERSION);
    if (!swVersion.isEmpty())
    {
        device["sw_version"] = swVersion;
    }

    String hwVersion = String(HW_VERSION);
    if (!hwVersion.isEmpty())
    {
        device["hw_version"] = hwVersion;
    }

    // Add configuration URL if we have a valid IP
    IPAddress localIP = WiFi.localIP();
    if (IPUtils::isSet(localIP))
    {
        device["configuration_url"] = "http://" + localIP.toString() + "/";
    }
}

void HAService::addDeviceAvailability(JsonDocument &config) const
{
    const String statusTopic = getStatusTopic();
    if (statusTopic.isEmpty())
        return;

    // The entity that shows the status topic stays available: it is the one that says "offline"
    if (statusTopic == (config["state_topic"] | ""))
        return;

    if (!config["availability"].is<JsonArray>())
    {
        // A single availability topic of the entity becomes the first entry of the list
        const String ownTopic = config["availability_topic"] | "";
        const String ownTemplate = config["availability_template"] | "";
        const String ownAvailable = config["payload_available"] | "";
        const String ownNotAvailable = config["payload_not_available"] | "";
        config.remove("availability_topic");
        config.remove("availability_template");

        JsonArray list = config["availability"].to<JsonArray>();
        if (!ownTopic.isEmpty())
        {
            JsonObject own = list.add<JsonObject>();
            own["topic"] = ownTopic;
            if (!ownTemplate.isEmpty())
                own["value_template"] = ownTemplate;
            if (!ownAvailable.isEmpty())
                own["payload_available"] = ownAvailable;
            if (!ownNotAvailable.isEmpty())
                own["payload_not_available"] = ownNotAvailable;
            config.remove("payload_available");
            config.remove("payload_not_available");
        }
    }

    JsonArray list = config["availability"].as<JsonArray>();
    for (JsonObject entry : list)
    {
        if (statusTopic == (entry["topic"] | ""))
            return; // the same document is published again
    }

    // "online" / "offline" are the payloads Home Assistant expects by default
    JsonObject device = list.add<JsonObject>();
    device["topic"] = statusTopic;
    config["availability_mode"] = "all";
}

bool HAService::publishConfig(const String &component, const String &objectId, JsonDocument &config)
{
    if (!isReady())
        return false;

    // Set "~" abbreviation base
    config["~"] = getBaseTopic();

    // Unavailable in Home Assistant while this device is offline
    addDeviceAvailability(config);

    // Add device info if not already present
    if (!config["device"].is<JsonObject>())
    {
        addDeviceInfo(config);
    }

    // Build discovery topic: {prefix}{component}/{deviceId}/{objectId}/config
    String configTopic = _discoveryPrefix + component + "/" + _deviceId + "/" + objectId + "/config";

    String payload;
    serializeJson(config, payload);

    // Retire the pre-v1.6.0 config first so HA drops the old entity before the
    // new one arrives - otherwise it would keep both and suffix the new entity
    // ID with "_2". In the clearing pass of the unique_id switch nothing is published.
    if (retireOldConfigs(component, objectId, _deviceId))
        return true;

    int result = _mqttClient->publish(configTopic.c_str(), 0, true, payload.c_str(), 0, false);

    if (result != -1)
    {
        ESP_LOGI(TAG, "Published %s/%s config (%d bytes)", component.c_str(), objectId.c_str(), payload.length());
        return true;
    }
    else
    {
        ESP_LOGE(TAG, "Failed to publish %s/%s config", component.c_str(), objectId.c_str());
        return false;
    }
}

bool HAService::retireOldConfigs(const String &component, const String &objectId, const String &deviceId)
{
    if (deviceId != _deviceId)
        return false;

    purgeLegacyConfig(component, objectId, deviceId);

    if (!_mainConfigClearingPass)
        return false;

    // v1.6.1 switch, first pass: drop the entity of the previous unique_id (v1.6.0, or a config
    // of up to v1.2.x on the same topic). Published anew after the pause, the entity gets the
    // entity ID Home Assistant builds from device and entity name - not one it remembers from an
    // old firmware.
    if (_mqttClient != nullptr && _mqttClient->connected())
    {
        String topic = _discoveryPrefix + component + "/" + _deviceId + "/" + objectId + "/config";
        _mqttClient->publish(topic.c_str(), 0, true, "", 0, false);
    }
    return true;
}

void HAService::_clearMainDeviceConfigs(const std::vector<CallbackId> &callbackIds)
{
    ESP_LOGI(TAG, "Switching the entities of the main device to their v1.6.1 unique IDs");

    // Same publish run as below, for the main device only: every config is cleared instead of
    // published (retireOldConfigs()). Sub-device configs of a callback go out as usual.
    _mainConfigClearingPass = true;
    for (CallbackId id : callbackIds)
    {
        {
            Lock guard(this);
            if (!_enabled)
                break;
            _invokeCallback(_publishCallbacks, id);
        }
        vTaskDelay(pdMS_TO_TICKS(1));
    }
    {
        Lock guard(this);
        if (_enabled && _mainDevice)
            _mainDevice->publishAll();
    }
    _mainConfigClearingPass = false;

    // Let Home Assistant drop the entities first - a config with a new unique_id that arrives
    // while the old entity of the same topic still exists would be ignored.
    vTaskDelay(pdMS_TO_TICKS(MAIN_UNIQUE_ID_SWITCH_PAUSE_MS));
}

void HAService::purgeLegacyConfig(const String &component, const String &objectId, const String &deviceId)
{
    // Sub-devices always used their own (unchanged) ID as node_id, so only the
    // main device's discovery topics moved in v1.6.0.
    if (!_legacyPurgeArmed || _legacyDeviceId.isEmpty() || deviceId != _deviceId)
        return;

    if (_mqttClient == nullptr || !_mqttClient->connected())
        return;

    String legacyTopic = _discoveryPrefix + component + "/" + _legacyDeviceId +
                         "/" + objectId + "/config";
    _mqttClient->publish(legacyTopic.c_str(), 0, true, "", 0, false);
    ESP_LOGD(TAG, "Cleared legacy config topic %s", legacyTopic.c_str());
}

bool HAService::publish(const String &topic, const String &payload, int qos, bool retain, bool async)
{
    if (_mqttClient == nullptr || !_mqttClient->connected())
        return false;

    _purgeLegacyState(topic);

    return _mqttClient->publish(topic.c_str(), qos, retain, payload.c_str(), payload.length(), async) != -1;
}

void HAService::_purgeLegacyState(const String &topic)
{
    if (!_legacyPurgeArmed || _legacyBaseTopic.isEmpty())
        return;

    // Only topics under our own base topic have a legacy counterpart; discovery
    // config topics live under {prefix}{component}/... and are handled by
    // purgeLegacyConfig() instead.
    const String base = getBaseTopic();
    if (!topic.startsWith(base))
        return;

    String legacyTopic = _legacyBaseTopic + topic.substring(base.length());
    _mqttClient->publish(legacyTopic.c_str(), 0, true, "", 0, false);
    ESP_LOGD(TAG, "Cleared legacy state topic %s", legacyTopic.c_str());
}

uint32_t HAService::subscribe(const String &topic, MessageHandler callback, int qos)
{
    if (_mqttClient == nullptr || topic.isEmpty())
        return 0;

    const std::string key(topic.c_str());
    bool registerWithClient = false;
    xSemaphoreTake(_topicMutex, portMAX_DELAY);
    const uint32_t id = _nextSubscriptionId++;
    _topicHandlers[key] = TopicHandler{id, std::move(callback)};
    if (_clientTopics.insert(key).second)
        registerWithClient = true;
    xSemaphoreGive(_topicMutex);

    // Once per topic: the client keeps the registration and subscribes again on every connect
    if (registerWithClient)
        _mqttClient->onTopic(topic.c_str(), qos, [this, key](char *t, char *p, int r, int q, bool d)
                             { _dispatch(key, t, p, r, q, d); });
    return id;
}

void HAService::unsubscribe(const String &topic, uint32_t id)
{
    if (id == 0)
        return;
    xSemaphoreTake(_topicMutex, portMAX_DELAY);
    auto it = _topicHandlers.find(std::string(topic.c_str()));
    if (it != _topicHandlers.end() && it->second.id == id)
        _topicHandlers.erase(it);
    xSemaphoreGive(_topicMutex);
}

void HAService::_dispatch(const std::string &topic, char *msgTopic, char *payload, int retain, int qos, bool dup)
{
    // Copied under the lock, called outside it: the handler may subscribe or unsubscribe itself
    MessageHandler handler;
    xSemaphoreTake(_topicMutex, portMAX_DELAY);
    auto it = _topicHandlers.find(topic);
    if (it != _topicHandlers.end())
        handler = it->second.handler;
    xSemaphoreGive(_topicMutex);
    if (handler)
        handler(msgTopic, payload, retain, qos, dup);
}

// ============================================================================
// Entity lifecycle management
// ============================================================================

HAService::CallbackId HAService::onPublishAll(PublishAllCallback callback)
{
    Lock guard(this);
    CallbackId id = _nextCallbackId++;
    _publishCallbacks.emplace_back(id, std::move(callback));
    return id;
}

HAService::CallbackId HAService::onUnpublishAll(PublishAllCallback callback)
{
    Lock guard(this);
    CallbackId id = _nextCallbackId++;
    _unpublishCallbacks.emplace_back(id, std::move(callback));
    return id;
}

void HAService::removePublishAllCallback(CallbackId id)
{
    Lock guard(this);
    auto it = std::find_if(_publishCallbacks.begin(), _publishCallbacks.end(),
                           [id](const CallbackEntry &e) { return e.first == id; });
    if (it != _publishCallbacks.end())
        _publishCallbacks.erase(it);
}

void HAService::removeUnpublishAllCallback(CallbackId id)
{
    Lock guard(this);
    auto it = std::find_if(_unpublishCallbacks.begin(), _unpublishCallbacks.end(),
                           [id](const CallbackEntry &e) { return e.first == id; });
    if (it != _unpublishCallbacks.end())
        _unpublishCallbacks.erase(it);
}

void HAService::publishAll()
{
    if (!_enabled)
        return;

    if (_mqttClient == nullptr || !_mqttClient->connected())
    {
        ESP_LOGW(TAG, "publishAll() called but MQTT is not connected");
        return;
    }

    // Remember what is registered right now, then publish it piece by piece. The
    // registry lock is held per callback and per device only: another task that adds
    // or removes a device waits for one of them at most, never for the whole run.
    std::vector<CallbackId> callbackIds;
    std::vector<const HADevice *> subDevices;
    {
        Lock guard(this);
        callbackIds.reserve(_publishCallbacks.size());
        for (const CallbackEntry &entry : _publishCallbacks)
            callbackIds.push_back(entry.first);
        subDevices.reserve(_subDevices.size());
        for (const auto &dev : _subDevices)
            subDevices.push_back(dev.get());
    }

    ESP_LOGI(TAG, "Publishing all HA entities (%d callbacks, main+%d sub-devices)",
             (int)callbackIds.size(), (int)subDevices.size());

    // Not settled yet whether the sub-devices have the shared ids or ids of their own: the broker
    // tells (setSubDeviceIdsUndecided()). Without a sub-device there is nothing to ask for, and
    // nothing that waits for the answer.
    if (!_subIdsDecided && !subDevices.empty() && !_decideSubDeviceIds())
        return; // connection lost: the next run takes it up

    // The sub-devices changed the form of their ids: their entries of the other form go first.
    // Until then none of their configs is published (HADevice::publishConfig()).
    if (_subIdsDecided && _subIdsChanging() && (!_retireOtherSubDeviceIds() || _subIdsChanging()))
        return; // connection lost, or changed again meanwhile: the next run takes it up

    // v1.6.1 unique_id switch (once): clear the main device's configs first.
    if (_mainUniqueIdSwitchPending)
        _clearMainDeviceConfigs(callbackIds);

    // The integration can be switched off while this runs (the caller holds the registry
    // lock around unpublishAll() and setEnabled(false)). Checking under the same lock
    // makes this run stop there: what it sent before is removed by that unpublishAll(),
    // and nothing is sent after it.
    for (CallbackId id : callbackIds)
    {
        {
            Lock guard(this);
            if (!_enabled)
                return;
            _invokeCallback(_publishCallbacks, id);
        }
        vTaskDelay(pdMS_TO_TICKS(1));
    }

    {
        Lock guard(this);
        if (!_enabled)
            return;
        if (_mainDevice)
        {
            _syncMainDeviceIdentity();
            _mainDevice->publishAll();
        }
    }

    for (const HADevice *candidate : subDevices)
    {
        {
            Lock guard(this);
            if (!_enabled)
                return;
            // Publish the device only if it is still registered - it may have been
            // removed, and destroyed, since the list was taken. The pointer is merely
            // compared here, never dereferenced.
            for (auto &dev : _subDevices)
            {
                if (dev.get() == candidate)
                {
                    dev->publishAll();
                    break;
                }
            }
        }
        vTaskDelay(pdMS_TO_TICKS(1));
    }

    // Everything has now been (re)published under the current topic tree, and
    // each publish cleared its pre-v1.6.0 counterpart on the way. Nothing left
    // to purge - stop paying for the check on every subsequent publish.
    if (_legacyPurgeArmed)
    {
        ESP_LOGI(TAG, "Legacy HA topic purge complete");
        _legacyPurgeArmed = false;
    }

    // Every main-device config went out with its new unique_id: record the switch, so the entities
    // are not dropped and created again on the next connect. A run cut short by a lost connection
    // leaves it pending - the next run repeats it, which is harmless.
    if (_mainUniqueIdSwitchPending && _mqttClient != nullptr && _mqttClient->connected())
    {
        _mainUniqueIdSwitchPending = false;
        _storeIdentityState();
        ESP_LOGI(TAG, "Entities of the main device published with their v1.6.1 unique IDs");
    }
}

void HAService::requestLeftoverSweep()
{
    if (_publishTaskHandle != nullptr)
        xTaskNotifyGive(_publishTaskHandle);
}

void HAService::requestPublishAll()
{
    if (_publishTaskHandle != nullptr)
    {
        _publishRequested = true;
        xTaskNotifyGive(_publishTaskHandle);
    }
    else
        publishAll();
}

void HAService::unpublishAll()
{
    if (!_enabled)
        return;

    if (_mqttClient == nullptr || !_mqttClient->connected())
    {
        ESP_LOGW(TAG, "unpublishAll() called but MQTT is not connected");
        return;
    }

    // Same pattern as publishAll(): take the lists, then work through them with the
    // registry lock held per callback and per device.
    std::vector<CallbackId> callbackIds;
    std::vector<const HADevice *> subDevices;
    {
        Lock guard(this);
        callbackIds.reserve(_unpublishCallbacks.size());
        for (const CallbackEntry &entry : _unpublishCallbacks)
            callbackIds.push_back(entry.first);
        subDevices.reserve(_subDevices.size());
        for (const auto &dev : _subDevices)
            subDevices.push_back(dev.get());
    }

    ESP_LOGI(TAG, "Unpublishing all HA entities (%d callbacks, main+%d sub-devices)",
             (int)callbackIds.size(), (int)subDevices.size());

    for (CallbackId id : callbackIds)
        _invokeCallback(_unpublishCallbacks, id);

    {
        Lock guard(this);
        if (_mainDevice)
            _mainDevice->unpublishAll();
    }

    for (const HADevice *candidate : subDevices)
    {
        Lock guard(this);
        for (auto &dev : _subDevices)
        {
            if (dev.get() == candidate)
            {
                dev->unpublishAll();
                dev->stopWatchingConfig();
                break;
            }
        }
    }

    // Nothing of this device is in Home Assistant any more
    xSemaphoreTake(_sweepMutex, portMAX_DELAY);
    _conflicts.clear();
    xSemaphoreGive(_sweepMutex);
    _conflictsUnseen = false;
}

void HAService::_invokeCallback(const std::vector<CallbackEntry> &callbacks, CallbackId id)
{
    Lock guard(this);

    auto it = std::find_if(callbacks.begin(), callbacks.end(),
                           [id](const CallbackEntry &e) { return e.first == id; });
    if (it == callbacks.end() || !it->second)
        return; // deregistered since the list was taken

    // Run a copy: the callback may register or remove callbacks itself, which would
    // move or destroy the vector element it is running from.
    PublishAllCallback callback = it->second;
    callback();
}

// ============================================================================
// Devices
// ============================================================================

HADevice &HAService::mainDevice()
{
    Lock guard(this);
    _ensureMainDevice();
    return *_mainDevice;
}

HADevice *HAService::addSubDevice(std::unique_ptr<HADevice> device)
{
    if (!device)
        return nullptr;

    Lock guard(this);

    // Wire in the main device relationship if not already set by the caller.
    HADeviceIdentity &id = device->identity();
    if (id.viaDevice.isEmpty())
        id.viaDevice = _deviceId;
    if (id.topicNamespace.isEmpty())
        id.topicNamespace = _deviceId;

    HADevice *raw = device.get();
    _subDevices.push_back(std::move(device));

    // Publish immediately when MQTT is already connected.
    if (isReady())
    {
        ESP_LOGI(TAG, "Adding sub-device '%s' - publishing immediately", raw->getDeviceId().c_str());
        raw->publishAll();
        // Its configs are held while the form of the ids is not settled: the publish task asks
        // the broker, now that there is a sub-device to ask for
        if (!_subIdsDecided)
            requestPublishAll();
    }
    else
    {
        ESP_LOGI(TAG, "Adding sub-device '%s' - will publish on next connect", raw->getDeviceId().c_str());
    }

    return raw;
}

bool HAService::removeSubDevice(const String &deviceId)
{
    // Holding the lock makes this wait for a publishAll() that is busy with the
    // device, so the device is never destroyed underneath it.
    Lock guard(this);

    for (auto it = _subDevices.begin(); it != _subDevices.end(); ++it)
    {
        if (*it && (*it)->getDeviceId() == deviceId)
        {
            ESP_LOGI(TAG, "Removing sub-device '%s'", deviceId.c_str());
            (*it)->unpublishAll();
            (*it)->stopWatchingConfig();
            _subDevices.erase(it);
            _forgetConflict(deviceId);
            // Its entries of the form the ids are changing from are not cleared by this. (Not
            // connected: the leftover sweep finds them after the next connect.)
            if (_subIdsChanging() && isReady())
                _retireAlso.emplace_back(deviceId.c_str());
            return true;
        }
    }

    ESP_LOGW(TAG, "removeSubDevice('%s'): device not found", deviceId.c_str());
    return false;
}

void HAService::_ensureMainDevice()
{
    if (_mainDevice)
        return;

    HADeviceIdentity identity;
    identity.id = _deviceId;
    identity.name = _deviceName;
    identity.manufacturer = _manufacturer;
    identity.model = _model;
    identity.swVersion = String(APP_VERSION);
    identity.hwVersion = String(HW_VERSION);
    // Empty namespace - the main device sits directly under the discovery
    // prefix at {prefix}{deviceId}.
    identity.topicNamespace = String();

    _mainDevice = std::unique_ptr<HADevice>(new HADevice(this, std::move(identity)));
}

void HAService::_syncMainDeviceIdentity()
{
    if (!_mainDevice)
        return;

    HADeviceIdentity &id = _mainDevice->identity();
    id.id = _deviceId;
    id.name = _deviceName;
    id.manufacturer = _manufacturer;
    id.model = _model;
    id.swVersion = String(APP_VERSION);
    id.hwVersion = String(HW_VERSION);
    id.topicNamespace = String();

    IPAddress localIP = WiFi.localIP();
    if (IPUtils::isSet(localIP))
    {
        id.configurationUrl = "http://" + localIP.toString() + "/";
    }
}

// ============================================================================
// Private methods
// ============================================================================

String HAService::uniqueIdPrefix(const String &deviceId) const
{
    return (deviceId == _deviceId) ? _deviceId + "_main" : discoveryId(deviceId);
}

void HAService::_loadMainUniqueIdState()
{
    _mainUniqueIdSwitchPending = true;
    _brokerSubIdsOwn = false;
    File file = ESPFS.open(MAIN_UNIQUE_ID_FILE, "r");
    if (!file)
        return;

    JsonDocument doc;
    if (deserializeJson(doc, file) == DeserializationError::Ok)
    {
        if ((doc["main_unique_id_scheme"] | 0) >= MAIN_UNIQUE_ID_SCHEME)
            _mainUniqueIdSwitchPending = false;
        _brokerSubIdsOwn = doc["sub_device_ids_own"] | false;
    }
    file.close();
}

void HAService::_storeIdentityState()
{
    File file = ESPFS.open(MAIN_UNIQUE_ID_FILE, "w");
    if (!file)
    {
        ESP_LOGE(TAG, "Could not write %s", MAIN_UNIQUE_ID_FILE);
        return;
    }

    JsonDocument doc;
    doc["main_unique_id_scheme"] = _mainUniqueIdSwitchPending ? 0 : MAIN_UNIQUE_ID_SCHEME;
    doc["sub_device_ids_own"] = _brokerSubIdsOwn.load();
    serializeJson(doc, file);
    file.close();
}

// ============================================================================
// Ids of the sub-devices towards Home Assistant
// ============================================================================

bool HAService::_retireOtherSubDeviceIds()
{
    const bool own = _subIdsOwn;
    String base, discoveryPrefix;
    std::vector<std::string> ids;
    {
        Lock guard(this);
        base = getBaseTopic() + "/";
        discoveryPrefix = _discoveryPrefix;
        for (const auto &dev : _subDevices)
            if (dev)
                ids.emplace_back(dev->getDeviceId().c_str());
    }
    ESP_LOGI(TAG, "The sub-devices change to %s in Home Assistant: clearing their entries of the other form",
             own ? "ids of their own" : "the shared ids");

    // Wildcards in a prefix would subscribe to more than the configs of the sub-devices
    const bool searchable = base.indexOf('#') < 0 && base.indexOf('+') < 0 && !discoveryPrefix.isEmpty() &&
                            discoveryPrefix.indexOf('#') < 0 && discoveryPrefix.indexOf('+') < 0;
    size_t cleared = 0;
    for (size_t next = 0; searchable;)
    {
        {
            Lock guard(this);
            for (const std::string &id : _retireAlso)
                ids.push_back(id);
            _retireAlso.clear();
        }
        if (next >= ids.size())
            break;
        const size_t end = std::min(ids.size(), next + SUB_ID_SWITCH_CHUNK);

        // The configs of these sub-devices under the form they had: found like the topics of
        // leftovers - retained, and pointing to the base topic of this device
        xSemaphoreTake(_sweepMutex, portMAX_DELAY);
        _sweepBase = base.c_str();
        _sweepConfigPrefix = discoveryPrefix.c_str();
        _sweepIds.clear();
        _sweepIds.insert(ids.begin() + next, ids.begin() + end);
        _sweepTopics.clear();
        xSemaphoreGive(_sweepMutex);
        _sweepPhase = SweepPhase::FIND_TOPICS;
        std::vector<String> subscribed;
        for (size_t i = next; i < end; i++)
        {
            const String node = own ? String(ids[i].c_str()) : String(ids[i].c_str()) + _idSuffix.c_str();
            subscribed.push_back(discoveryPrefix + "+/" + node + "/+/config");
            _mqttClient->subscribe(subscribed.back().c_str(), 0);
        }
        next = end;
        // The broker delivers them at once - a hundred and more of them. Waited for until none
        // has come for a while, as a slow connection takes longer than a fixed time allows.
        size_t found = 0;
        for (uint32_t waited = 0; waited < SUB_ID_SWITCH_FIND_MAX_MS && isReady();)
        {
            const uint32_t step = waited == 0 ? SUB_ID_SWITCH_FIND_MS : SUB_ID_SWITCH_QUIET_MS;
            vTaskDelay(pdMS_TO_TICKS(step));
            waited += step;
            xSemaphoreTake(_sweepMutex, portMAX_DELAY);
            const size_t now = _sweepTopics.size();
            xSemaphoreGive(_sweepMutex);
            if (now == found)
                break;
            found = now;
        }
        _sweepPhase = SweepPhase::IDLE;
        const bool connected = isReady();
        if (_mqttClient->connected())
            for (const String &filter : subscribed)
                _mqttClient->unsubscribe(filter.c_str());
        std::vector<std::string> topics;
        xSemaphoreTake(_sweepMutex, portMAX_DELAY);
        topics.swap(_sweepTopics);
        _sweepIds.clear();
        xSemaphoreGive(_sweepMutex);
        if (!connected)
            return false;
        for (const std::string &topic : topics)
            if (_mqttClient->publish(topic.c_str(), 0, true, "", 0, false) != -1)
                cleared++;
    }

    if (cleared != 0)
    {
        ESP_LOGI(TAG, "Cleared %u discovery configs of the other form", (unsigned)cleared);
        // Let Home Assistant drop the entities first: the new ones take over their entity IDs
        vTaskDelay(pdMS_TO_TICKS(MAIN_UNIQUE_ID_SWITCH_PAUSE_MS));
    }
    if (!isReady())
        return false;
    _brokerSubIdsOwn = own;
    _storeIdentityState();
    return true;
}

void HAService::_probeOnMessage(const char *topic)
{
    if (_sweepPhase.load() != SweepPhase::FIND_TOPICS)
        return;
    xSemaphoreTake(_sweepMutex, portMAX_DELAY);
    const bool marker = !_probeTopic.empty() && _probeTopic == topic;
    xSemaphoreGive(_sweepMutex);
    if (marker)
        _probeAnswered = true;
}

bool HAService::_decideSubDeviceIds()
{
    String base, discoveryPrefix;
    std::vector<std::string> ids;
    {
        Lock guard(this);
        base = getBaseTopic() + "/";
        discoveryPrefix = _discoveryPrefix;
        for (const auto &dev : _subDevices)
            if (dev)
                ids.emplace_back(dev->getDeviceId().c_str());
    }
    _ensureMessageCallback();

    // Wildcards in a prefix would subscribe to more than the configs of the sub-devices
    const bool searchable = base.indexOf('#') < 0 && base.indexOf('+') < 0 && !discoveryPrefix.isEmpty() &&
                            discoveryPrefix.indexOf('#') < 0 && discoveryPrefix.indexOf('+') < 0;
    // A marker below the discovery prefix, published after the subscriptions: when it comes back
    // the broker has worked through them, and it lets this device read there at all. Home
    // Assistant does not listen on a topic of this form.
    const String marker = discoveryPrefix + _deviceId + "/probe";
    bool found = false;
    bool readable = searchable;
    for (size_t next = 0; readable && !found && next < ids.size();)
    {
        const size_t end = std::min(ids.size(), next + SUB_ID_SWITCH_CHUNK);

        // The configs of these sub-devices under the shared ids, as far as they point to the base
        // topic of this device - collected like those of a change of the form
        xSemaphoreTake(_sweepMutex, portMAX_DELAY);
        _sweepBase = base.c_str();
        _sweepConfigPrefix = discoveryPrefix.c_str();
        _sweepIds.clear();
        _sweepIds.insert(ids.begin() + next, ids.begin() + end);
        _sweepTopics.clear();
        _probeTopic = marker.c_str();
        xSemaphoreGive(_sweepMutex);
        _probeAnswered = false;
        _sweepPhase = SweepPhase::FIND_TOPICS;
        std::vector<String> subscribed;
        for (size_t i = next; i < end; i++)
        {
            subscribed.push_back(discoveryPrefix + "+/" + ids[i].c_str() + "/+/config");
            _mqttClient->subscribe(subscribed.back().c_str(), 0);
        }
        subscribed.push_back(marker);
        _mqttClient->subscribe(marker.c_str(), 0);
        next = end;

        auto hits = [this]()
        {
            xSemaphoreTake(_sweepMutex, portMAX_DELAY);
            const size_t count = _sweepTopics.size();
            xSemaphoreGive(_sweepMutex);
            return count;
        };
        bool answered = false;
        for (int attempt = 0; attempt < 2 && !answered && isReady(); attempt++)
        {
            _mqttClient->publish(marker.c_str(), 0, false, "1", 1, false);
            for (uint32_t waited = 0; waited < SUB_ID_PROBE_MAX_MS && isReady() && hits() == 0; waited += SUB_ID_PROBE_STEP_MS)
            {
                if ((answered = _probeAnswered.load()))
                    break;
                vTaskDelay(pdMS_TO_TICKS(SUB_ID_PROBE_STEP_MS));
            }
        }
        // A broker may deliver what it retains after the marker: it gets the time a change of the
        // form gives it
        if (answered && hits() == 0 && isReady())
            vTaskDelay(pdMS_TO_TICKS(SUB_ID_SWITCH_FIND_MS));

        _sweepPhase = SweepPhase::IDLE;
        const bool connected = isReady();
        if (_mqttClient->connected())
            for (const String &filter : subscribed)
                _mqttClient->unsubscribe(filter.c_str());
        xSemaphoreTake(_sweepMutex, portMAX_DELAY);
        const size_t count = _sweepTopics.size();
        _sweepTopics.clear();
        _sweepIds.clear();
        _probeTopic.clear();
        xSemaphoreGive(_sweepMutex);
        if (!connected)
            return false;
        if (count != 0)
            found = true;
        else if (!answered)
            readable = false;
    }

    bool own = false;
    if (found)
        ESP_LOGI(TAG, "The broker holds the sub-devices of this device under the shared ids: they keep them");
    else if (!readable)
        ESP_LOGW(TAG, "The discovery topics cannot be read back from the broker: the sub-devices keep the shared ids");
    else
    {
        own = true;
        ESP_LOGI(TAG, "The broker holds no sub-device of this device under the shared ids: they get ids of their own");
    }

    // Set by somebody meanwhile (setOwnSubDeviceIds()): that holds
    if (_subIdsDecided.load())
        return true;
    _subIdsOwn = own;
    // Nothing of the shared form is there to clear. With the shared ids kept, entries under ids
    // of their own - if the record says there are any - are cleared by the change that follows.
    if (own)
        _brokerSubIdsOwn = true;
    _subIdsDecided = true;
    _storeIdentityState();
    if (_subIdsDecidedCallback)
        _subIdsDecidedCallback(own);
    return true;
}

// ============================================================================
// Sub-devices another device publishes as well
// ============================================================================

uint32_t HAService::_topicHash(const char *topic)
{
    uint32_t hash = 2166136261u; // FNV-1a
    for (const char *c = topic; *c != '\0'; c++)
        hash = (hash ^ (uint8_t)*c) * 16777619u;
    return hash;
}

void HAService::watchSubDeviceConfig(const String &configTopic)
{
    if (_mqttClient == nullptr || configTopic.isEmpty())
        return;
    const uint32_t hash = _topicHash(configTopic.c_str());
    const String ownBase = getBaseTopic() + "/";
    xSemaphoreTake(_sweepMutex, portMAX_DELAY);
    auto at = std::lower_bound(_watched.begin(), _watched.end(), hash);
    if (at == _watched.end() || *at != hash)
        _watched.insert(at, hash);
    if (_watchOwnBase != ownBase.c_str())
        _watchOwnBase = ownBase.c_str();
    xSemaphoreGive(_sweepMutex);
    // Every time: the subscription does not outlast the connection. What the broker retains
    // there comes at once - before the config that is published next.
    if (_mqttClient->connected())
        _mqttClient->subscribe(configTopic.c_str(), 0);
}

void HAService::unwatchSubDeviceConfig(const String &configTopic)
{
    if (_mqttClient == nullptr || configTopic.isEmpty())
        return;
    const uint32_t hash = _topicHash(configTopic.c_str());
    xSemaphoreTake(_sweepMutex, portMAX_DELAY);
    auto at = std::lower_bound(_watched.begin(), _watched.end(), hash);
    if (at != _watched.end() && *at == hash)
        _watched.erase(at);
    xSemaphoreGive(_sweepMutex);
    if (_mqttClient->connected())
        _mqttClient->unsubscribe(configTopic.c_str());
}

void HAService::_watchOnMessage(const char *topic, const char *payload)
{
    static const char CONFIG[] = "/config";
    const size_t length = strlen(topic);
    if (payload[0] == '\0' || length <= sizeof(CONFIG) || strcmp(topic + length - (sizeof(CONFIG) - 1), CONFIG) != 0)
        return;
    const uint32_t hash = _topicHash(topic);

    std::string id, other;
    bool isNew = false;
    xSemaphoreTake(_sweepMutex, portMAX_DELAY);
    const bool watched = std::binary_search(_watched.begin(), _watched.end(), hash);
    // A config of this device points to its base topic; any other was published by somebody else
    if (watched && !_watchOwnBase.empty() && strstr(payload, _watchOwnBase.c_str()) == nullptr)
    {
        // {prefix}{component}/{node}/{object}/config: the node is the third level from the end
        const char *node = topic + length - (sizeof(CONFIG) - 1);
        for (int levels = 0; node > topic && levels < 2;)
            levels += (*--node == '/');
        if (node > topic)
        {
            const char *start = node + 1;
            const char *stop = strchr(start, '/');
            id.assign(start, stop != nullptr ? (size_t)(stop - start) : strlen(start));
        }
        // "~":"{prefix}{other device}/{sub-device}"
        const char *tilde = strstr(payload, "\"~\"");
        if (tilde != nullptr)
            for (tilde += 3; *tilde == ' ' || *tilde == ':';)
                tilde++;
        if (tilde != nullptr && *tilde == '"')
        {
            tilde++;
            const char *quote = strchr(tilde, '"');
            std::string value(tilde, quote != nullptr ? (size_t)(quote - tilde) : strlen(tilde));
            const size_t last = value.rfind('/');
            if (last != std::string::npos)
            {
                value.erase(last);
                const size_t before = value.rfind('/');
                other = before == std::string::npos ? value : value.substr(before + 1);
            }
        }
        if (!id.empty())
        {
            auto known = std::find_if(_conflicts.begin(), _conflicts.end(), [&](const Conflict &c)
                                      { return c.id == id; });
            if (known != _conflicts.end())
            {
                known->other = other;
                known->seenMs = millis();
            }
            else if (_conflicts.size() < MAX_CONFLICTS)
            {
                _conflicts.push_back(Conflict{id, other, (uint32_t)millis()});
                isNew = true;
            }
        }
    }
    xSemaphoreGive(_sweepMutex);
    if (isNew)
    {
        _conflictsUnseen = true;
        ESP_LOGW(TAG, "Sub-device '%s' is published to Home Assistant by '%s' as well: Home Assistant follows only one of the two",
                 id.c_str(), other.empty() ? "another device" : other.c_str());
    }
}

void HAService::_forgetConflict(const String &subDeviceId)
{
    xSemaphoreTake(_sweepMutex, portMAX_DELAY);
    for (size_t i = _conflicts.size(); i-- > 0;)
        if (_conflicts[i].id == subDeviceId.c_str())
            _conflicts.erase(_conflicts.begin() + i);
    const bool none = _conflicts.empty();
    xSemaphoreGive(_sweepMutex);
    if (none)
        _conflictsUnseen = false;
}

std::vector<HAService::SubDeviceConflict> HAService::subDeviceConflicts()
{
    std::vector<Conflict> noted;
    xSemaphoreTake(_sweepMutex, portMAX_DELAY);
    noted = _conflicts;
    xSemaphoreGive(_sweepMutex);

    std::vector<SubDeviceConflict> conflicts;
    const uint32_t now = millis();
    Lock guard(this);
    for (const Conflict &conflict : noted)
    {
        SubDeviceConflict entry;
        entry.id = conflict.id.c_str();
        entry.other = conflict.other.c_str();
        entry.seconds = (now - conflict.seenMs) / 1000;
        for (const auto &dev : _subDevices)
            if (dev && dev->getDeviceId() == entry.id)
            {
                entry.name = dev->identity().name;
                entry.area = dev->identity().suggestedArea;
            }
        conflicts.push_back(entry);
    }
    return conflicts;
}

void HAService::_updateLegacyTopicIdentity()
{
    const String legacyNamespace = HAUtils::slugify(_deviceName, '-', false);
    const String legacyDeviceId  = legacyNamespace + "-" + SettingValue::getUniqueId();
    const String legacyBaseTopic = _discoveryPrefix + legacyNamespace + "/" + legacyDeviceId;

    // Store each value only if it actually differs - an identical value means
    // there is nothing stale at that address to clear. The two are independent:
    // a display name of exactly APP_NAME yields the same device ID but still a
    // different base topic, because the old scheme carried a namespace level.
    _legacyDeviceId  = (legacyDeviceId == _deviceId) ? String() : legacyDeviceId;
    _legacyBaseTopic = (legacyBaseTopic == getBaseTopic()) ? String() : legacyBaseTopic;
}
