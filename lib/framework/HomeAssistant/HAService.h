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

#include <Arduino.h>
#include <ArduinoJson.h>
#include <PsychicMqttClient.h>
#include <WiFi.h>
#include <IPUtils.h>
#include <SettingValue.h>
#include <atomic>
#include <functional>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <vector>

#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>

#include <HomeAssistant/HADeviceIdentity.h>

class HADevice;

#ifndef APP_VERSION
#define APP_VERSION "unknown"
#endif

#ifndef HW_VERSION
#define HW_VERSION ""
#endif

#ifndef APP_NAME
#define APP_NAME "ESP32 SvelteKit"
#endif

#define HA_DEFAULT_DISCOVERY_PREFIX "homeassistant/"

/**
 * StatefulService update originId used by HA endpoints to mark updates that
 * originated from a Home Assistant command. Lets downstream update handlers
 * distinguish HA-triggered changes from local/HTTP/Event changes.
 */
#define HA_ORIGIN_ID "ha"

/**
 * @brief Home Assistant MQTT Discovery service
 *
 * Manages a single HA device and provides helpers for:
 * - Device identity and config JSON generation
 * - MQTT discovery topic formatting
 * - Entity config publishing with automatic device info attachment
 * - State publishing and command subscription helpers
 *
 * Framework services (HAUpdateService, HADiagnosticService) and project code
 * use this shared utility to register and manage HA entities.
 *
 * Usage:
 * @code
 * // In ESP32SvelteKit or project code:
 * haService->setDeviceName("My Device");
 * haService->setManufacturer("My Company");
 * haService->setModel("Model X");
 * haService->setEnabled(true);
 * haService->setDiscoveryPrefix("homeassistant/");
 *
 * // Register publish callback for custom entities
 * haService->onPublishAll([this]() {
 *     // Publish custom entity configs and states here
 * });
 * @endcode
 */
class HAService
{
public:
    static constexpr const char *TAG = "HAService";

    using PublishAllCallback = std::function<void()>;
    using CallbackId = uint32_t;
    static constexpr CallbackId INVALID_CALLBACK_ID = UINT32_MAX;

    HAService(PsychicMqttClient *mqttClient);
    ~HAService();

    /**
     * @brief Initialize the service
     *
     * Starts a persistent publish task that blocks on a task notification and
     * calls publishAll() when woken. Registers an MQTT onConnect handler that
     * notifies (wakes) this task on every (re)connect. requestPublishAll()
     * wakes it as well.
     *
     * Routing publishAll() through a dedicated task - instead of calling it
     * directly from the MQTT event callback - keeps the MQTT event thread free,
     * which is required for synchronous (async=false) publishes during the
     * publish-all sequence to avoid deadlocking on the same thread.
     */
    void begin();

    // ========================================================================
    // Configuration
    // ========================================================================

    /**
     * @brief Set the device display name for Home Assistant
     *
     * Purely cosmetic - this feeds `device.name` in the discovery payload only.
     * MQTT topics and the device identity are derived from APP_NAME, so
     * renaming is safe and never moves topics or re-registers the device.
     *
     * @param name Device name (e.g., "Genius Gateway")
     */
    void setDeviceName(const String &name);

    /**
     * @brief Set the device manufacturer
     * @param manufacturer Manufacturer name
     */
    void setManufacturer(const String &manufacturer);

    /**
     * @brief Set the device model
     * @param model Model name
     */
    void setModel(const String &model);

    /**
     * @brief Set the MQTT discovery prefix
     * @param prefix Discovery prefix (e.g., "homeassistant/")
     */
    void setDiscoveryPrefix(const String &prefix);

    /**
     * @brief Enable or disable HA integration
     * @param enabled true to enable
     */
    void setEnabled(bool enabled);

    /**
     * @brief Opt-in: let sub-device entity IDs follow the user-defined label
     *
     * This service only stores the flag. Sub-device owners read it via
     * renameEntityIds() and are responsible for the rest: naming the HA device
     * after the label (e.g. a detector's location), sending explicit entity
     * IDs (HADevice::setEntityIdPrefix) and, when the label changes, clearing
     * the retained discovery configs before publishing them again so HA adopts
     * the new entity IDs. References to the old IDs in automations, scripts
     * and dashboards have to be updated by the user.
     *
     * @param enabled true to enable
     */
    void setRenameEntityIds(bool enabled);

    /** @brief Whether sub-device entity IDs follow the user-defined label (see setRenameEntityIds) */
    bool renameEntityIds() const { return _renameEntityIds; }

    /**
     * @brief Give the sub-devices ids of their own in Home Assistant, or the shared ones
     *
     * A sub-device is known to Home Assistant by its id: the node of its discovery topics, its
     * device identifier and the start of the unique ids of its entities. With the shared ids
     * (the default, and the only form up to v1.7.0) that is the id the project gave it. Two
     * devices that have the same sub-device then write the same discovery configs, and Home
     * Assistant follows whichever published last - see subDeviceConflicts().
     *
     * With ids of their own the id of this device is appended (discoveryId()): nothing another
     * device publishes is touched, and Home Assistant shows the sub-devices of this device next
     * to those of the other. The entity IDs are asked for as with the shared ids; Home Assistant
     * numbers those that are taken. The state and command topics are the same in both forms -
     * they are below the base topic of this device anyway.
     *
     * Changing the form takes effect with the next publishAll(): the publish task first clears
     * the discovery configs of the other form that point to this device, lets Home Assistant
     * drop them, and then publishes everything anew. Home Assistant creates the devices and
     * entities again - what the user set for them there is lost. The form the broker holds is
     * recorded, so a change made while MQTT was not connected is caught up on later.
     */
    void setOwnSubDeviceIds(bool own);

    /**
     * @brief Leave the form of the sub-device ids to what the broker holds
     *
     * For a device whose form nobody has set: one that was in Home Assistant before the ids of
     * their own existed must keep the shared ids, or Home Assistant would create its sub-devices
     * anew; a device that is new there starts with ids of its own, so that it never collides
     * with another device. The next publishAll() that has a sub-device to publish asks the
     * broker for the discovery configs of the sub-devices under the shared ids. If one of them
     * points to this device, the shared ids stay; if none does, the ids become its own. A broker
     * that does not let the device read the discovery topics back leaves the shared ids. Until
     * then no config of a sub-device is published. The outcome is reported through
     * onSubDeviceIdsDecided() and is then as if it had been set.
     */
    void setSubDeviceIdsUndecided();

    /** @brief Whether the form of the sub-device ids is settled (see setSubDeviceIdsUndecided) */
    bool subDeviceIdsDecided() const { return _subIdsDecided; }

    using SubDeviceIdsDecidedCallback = std::function<void(bool own)>;

    /** @brief Called from the publish task when the broker has settled the form (see setSubDeviceIdsUndecided) */
    void onSubDeviceIdsDecided(SubDeviceIdsDecidedCallback callback) { _subIdsDecidedCallback = std::move(callback); }

    /** @brief Whether the sub-devices have ids of their own in Home Assistant (see setOwnSubDeviceIds) */
    bool ownSubDeviceIds() const { return _subIdsOwn; }

    /**
     * @brief The id a device has towards Home Assistant
     *
     * Node of its discovery topics, device identifier and start of the unique ids. The id of
     * the device itself, unless it is a sub-device with an id of its own (setOwnSubDeviceIds()).
     */
    String discoveryId(const String &deviceId) const;

    /**
     * @brief True while the configs of the sub-devices must not be published
     *
     * From a change of the form of their ids (setOwnSubDeviceIds()) until the entries of the
     * other form are cleared, and while the form is not settled (setSubDeviceIdsUndecided()).
     * Their states go out as usual.
     */
    bool subDeviceConfigsHeld() const { return !_subIdsDecided.load() || _subIdsChanging(); }

    // ========================================================================
    // Sub-devices another device publishes as well
    // ========================================================================

    /// A sub-device whose discovery config another device published (shared ids only)
    struct SubDeviceConflict
    {
        String id;        ///< Id of the sub-device
        String name;      ///< Its name, empty if it is no longer registered
        String area;      ///< The area it suggests to Home Assistant, if any
        String other;     ///< Id of the device that published it as well
        uint32_t seconds; ///< How long ago that was seen last
    };

    /**
     * @brief The sub-devices another device publishes to Home Assistant as well
     *
     * With the shared ids the service watches one discovery config of every sub-device. A
     * config that arrives there and points to the base topic of another device was published
     * by that device: both have the sub-device, and Home Assistant listens to one of them only.
     * Noted since the start; forgotten when the sub-device is removed, when the sub-devices get
     * ids of their own, and when the integration is switched off.
     */
    std::vector<SubDeviceConflict> subDeviceConflicts();

    /** @brief Whether a conflict was noted that nobody acknowledged yet (acknowledgeSubDeviceConflicts()) */
    bool subDeviceConflictsUnseen() const { return _conflictsUnseen; }

    /** @brief A user has seen the conflicts noted so far */
    void acknowledgeSubDeviceConflicts() { _conflictsUnseen = false; }

    /** @brief Watch a discovery config topic of a sub-device for configs of other devices (HADevice) */
    void watchSubDeviceConfig(const String &configTopic);

    /** @brief Stop watching a discovery config topic (HADevice) */
    void unwatchSubDeviceConfig(const String &configTopic);

    // ========================================================================
    // State queries
    // ========================================================================

    /** @brief Check if HA integration is enabled */
    bool isEnabled() const { return _enabled; }

    /** @brief Check if HA integration is enabled and MQTT is connected */
    bool isReady() const;

    /**
     * @brief The integration is on and MQTT is switched on, but the broker is not connected
     *
     * Whatever is removed in that state, Home Assistant is not told: unpublishing needs the
     * connection, and nothing makes up for it later. The entry stays in Home Assistant until it is
     * removed there. A caller that removes something can tell its user so.
     */
    bool isCutOff() const;

    /** @brief Whether MQTT is switched on at all - with MQTT off nobody waits for Home Assistant (see isCutOff()) */
    void setMqttEnabledProvider(std::function<bool()> provider) { _mqttEnabledProvider = std::move(provider); }

    /** @brief Get the unique device identifier (e.g., "genius-gateway-aabbcc") */
    String getDeviceId() const { return _deviceId; }

    /**
     * @brief Start of the unique_id of an entity of the given device
     *
     * Entities of the main (gateway) device use "<deviceId>_main". The plain device ID was the
     * unique_id base up to v1.2.x, and Home Assistant still knows the entities of that time: it
     * would bring them back with their old entity IDs. Sub-devices keep their device ID.
     *
     * @param deviceId Device the entity belongs to (main device or a sub-device)
     * @return Prefix for the entity's unique_id, followed by "_" and the object ID
     */
    String uniqueIdPrefix(const String &deviceId) const;

    /** @brief Get the MQTT discovery prefix (e.g., "homeassistant/") */
    String getDiscoveryPrefix() const { return _discoveryPrefix; }

    /**
     * @brief Get the base topic for state/command topics
     *
     * Used as MQTT "~" abbreviation base in discovery configs.
     * Format: {discoveryPrefix}{deviceId}
     * Example: "homeassistant/genius-gateway-aabbcc"
     */
    String getBaseTopic() const;

    /** @brief Get the MQTT client */
    PsychicMqttClient *getMqttClient() const { return _mqttClient; }

    /**
     * @brief Tell the service which topic says whether this device is connected.
     *
     * The MQTT status topic: retained "online" while connected, "offline" when the device
     * disconnects - set by the broker as the last will if the device just disappears. Every
     * discovery config gets it as availability, see addDeviceAvailability().
     *
     * @param provider Returns the topic; asked at every config publish, so a changed topic is picked up
     */
    void setStatusTopicProvider(std::function<String()> provider) { _statusTopicProvider = std::move(provider); }

    /** @brief The MQTT status topic of this device, empty if none was set (see setStatusTopicProvider) */
    String getStatusTopic() const { return _statusTopicProvider ? _statusTopicProvider() : String(); }

    // ========================================================================
    // MQTT Discovery helpers
    // ========================================================================

    /**
     * @brief Add device info block to a discovery config document
     *
     * Adds the "device" object with identifiers, name, manufacturer, model,
     * sw_version, hw_version, and configuration_url.
     *
     * @param doc JsonDocument to modify (adds "device" key)
     */
    void addDeviceInfo(JsonDocument &doc) const;

    /**
     * @brief Publish a discovery config for an entity
     *
     * Automatically sets the "~" abbreviation to baseTopic and adds device info
     * if not already present. The config topic follows HA convention:
     * {discoveryPrefix}{component}/{deviceId}/{objectId}/config
     *
     * @param component HA component type ("sensor", "switch", "button", "update", "binary_sensor")
     * @param objectId Unique object suffix (e.g., "free_heap", "restart")
     * @param config Pre-filled JsonDocument with entity config
     * @return true if publish succeeded
     */
    bool publishConfig(const String &component, const String &objectId, JsonDocument &config);

    /**
     * @brief Make an entity unavailable in Home Assistant while this device is offline.
     *
     * Adds the MQTT status topic to the availability of a discovery config. Without it Home
     * Assistant keeps showing the last state of an entity when the device has lost its
     * connection or has died. An availability the entity brings along is kept: the entity is
     * available only if the device is online and its own condition holds
     * (availability_mode "all"). A single availability_topic is moved into the availability
     * list for that, as Home Assistant accepts only one of the two forms.
     *
     * Left alone: an entity whose state topic is the status topic itself - it is the one that
     * shows "offline". No-op while no status topic is known. Called by publishConfig() of the
     * service and of HADevice, so every entity is covered.
     */
    void addDeviceAvailability(JsonDocument &config) const;

    /**
     * @brief Clear the pre-v1.6.0 discovery config topic for an entity.
     *
     * Up to v1.5.0 the discovery node_id was derived from the user-editable
     * display name, so upgrading moves every main-device config topic. Called
     * right after a successful config publish, this sends an empty retained
     * payload to the topic the entity used to live at, so Home Assistant drops
     * the stale duplicate instead of showing it as an unavailable ghost.
     *
     * No-op for sub-devices (their node_id never contained the display name)
     * and once the first full publishAll() after boot has completed.
     *
     * @param component HA component type the config was published under
     * @param objectId  Entity object ID
     * @param deviceId  node_id the config was published under
     */
    void purgeLegacyConfig(const String &component, const String &objectId, const String &deviceId);

    /**
     * @brief Retire what an entity's config replaces, right before it is published
     *
     * For the main device only (sub-devices never changed their topics or unique IDs):
     * clears the pre-v1.6.0 config topic (see purgeLegacyConfig()). During the first
     * publishAll() pass of the v1.6.1 unique_id switch it clears the current config
     * topic instead and tells the caller not to publish - see publishAll().
     *
     * @param component HA component type of the config
     * @param objectId  Entity object ID
     * @param deviceId  node_id the config is published under
     * @return true if the caller must not publish the config (clearing pass)
     */
    bool retireOldConfigs(const String &component, const String &objectId, const String &deviceId);

    /**
     * @brief Publish to a specific MQTT topic
     * @param topic Full MQTT topic
     * @param payload Message payload
     * @param qos QoS level (default 0)
     * @param retain Retain flag (default true)
     * @param async Asynchronous publish (default true). Set to false for synchronous publish.
     * @return true if publish succeeded
     */
    bool publish(const String &topic, const String &payload, int qos = 0, bool retain = true, bool async = true);

    /// Handler of the messages of one topic: (topic, payload, retain, qos, dup)
    using MessageHandler = std::function<void(char *, char *, int, int, bool)>;

    /**
     * @brief Subscribe a handler to a MQTT topic
     *
     * A topic is registered with the MQTT client only once, the first time; HAService then hands its
     * messages to the handler registered for it at that moment. A later call for the same topic
     * replaces the handler - entities subscribe again on every publishAll() (each MQTT connect) and
     * when a sub-device is re-created, and the client has no way to remove a registration, so
     * registering again each time would pile up callbacks and call each handler several times.
     *
     * @param topic Full MQTT topic
     * @param callback Message handler
     * @param qos QoS level (default 0), used for the first registration of the topic
     * @return ID of this registration for unsubscribe() (0 without a MQTT client)
     */
    uint32_t subscribe(const String &topic, MessageHandler callback, int qos = 0);

    /**
     * @brief Remove the handler of a topic, if it is still the one registered under @p id
     *
     * The MQTT subscription stays (the client cannot remove it); its messages are ignored until a
     * handler is subscribed again. A handler that replaced the one of @p id is left alone.
     */
    void unsubscribe(const String &topic, uint32_t id);

    // ========================================================================
    // Entity lifecycle management
    // ========================================================================

    /**
     * @brief Register a callback to be invoked during publishAll()
     *
     * Used by helpers that publish their own configs without going through
     * an HADevice (e.g., HAGroupedSensorPublisher / HAGroupedSwitchPublisher).
     * For per-entity registration, prefer HADevice::registerControl/Config/
     * Diagnostic, which routes through this service automatically.
     *
     * @param callback Function to call during publishAll()
     */
    CallbackId onPublishAll(PublishAllCallback callback);

    /**
     * @brief Register a callback to be invoked during unpublishAll()
     *
     * Used by HAGroupedSensorPublisher and HAGroupedSwitchPublisher to hook
     * into the service-level unpublish triggered when HA integration is disabled.
     *
     * @param callback Function to call during unpublishAll()
     */
    CallbackId onUnpublishAll(PublishAllCallback callback);

    /**
     * @brief Deregister a callback
     *
     * Returns only after a run of that callback that is in progress in another
     * task has finished, so the object behind it can be destroyed right after.
     */
    void removePublishAllCallback(CallbackId id);
    void removeUnpublishAllCallback(CallbackId id);

    /**
     * @brief Publish all registered entities
     *
     * Called on MQTT connect. Invokes all registered onPublishAll callbacks
     * and asks the main HADevice (and any sub-devices) to publish their
     * entities. Only executes if HA integration is enabled and MQTT is
     * connected.
     *
     * The registry lock (see Lock) is taken per callback and per device, not
     * for the whole sequence: other tasks can add or remove devices while a
     * publish-all runs and wait for one device at most. A device or callback
     * that was removed in the meantime is skipped.
     */
    void publishAll();

    /**
     * @brief Have the publish task run publishAll()
     *
     * Returns at once; the publishing happens in the task started by begin().
     * For callers that must not be held up by a full publish - an HTTP request
     * handler, for example. A request that arrives while a publish-all is
     * running leads to one more run afterwards, so the last request always
     * gets a complete publish with the settings current at that time.
     * Before begin() was called there is no task: publishAll() then runs in
     * the calling task.
     */
    void requestPublishAll();

    /**
     * @brief Remove all registered entities from Home Assistant
     *
     * Sends empty retained payloads to every discovery topic so HA deletes
     * the device and all its entities. Must be called while isReady() is true
     * (i.e. before setEnabled(false)).
     *
     * To switch the integration off, hold the registry lock (see Lock) around
     * unpublishAll() and setEnabled(false): a publishAll() that is running in
     * the publish task then cannot publish anything in between and stops as
     * soon as it sees the service disabled.
     */
    void unpublishAll();

    // ========================================================================
    // Leftovers of sub-devices
    // ========================================================================

    /// Asked for every leftover before it is cleared; false keeps it on the broker
    using LeftoverGuard = std::function<bool(const String &subDeviceId)>;

    /**
     * @brief Clear what sub-devices that no longer exist left behind on the broker
     *
     * A sub-device that is removed while MQTT is connected takes its retained topics with
     * it (removeSubDevice()). Removed while the broker is not reachable - or by a firmware
     * that did not clean up - its discovery configs and states stay, and Home Assistant
     * keeps showing the device for good.
     *
     * With this enabled, the publish task looks for such leftovers after every publishAll(),
     * that is after every MQTT connect:
     *  1. For a few seconds it subscribes to the topics below the base topic of this device.
     *     Every name on the level of the sub-devices that starts with `idPrefix`, has a
     *     retained topic and is not a registered sub-device is a leftover.
     *  2. For each leftover it subscribes to the topics of that sub-device and to its
     *     discovery configs ({prefix}+/{id}/+/config), and clears what the broker retains
     *     there. A config is only cleared if it points to the base topic of this device:
     *     another device that uses the same sub-device id keeps its entities.
     *
     * Only the base topic of this device and the config topics of the leftovers are
     * subscribed to, never the discovery prefix as a whole. A publish request that arrives
     * meanwhile ends the search; the publish that follows starts it again.
     *
     * @param idPrefix What the ids of the sub-devices that may be cleared start with
     * @param mayClear Called in the publish task for every leftover, without a lock held.
     *                 Return false while the list the sub-devices come from is not known to
     *                 be complete - a list that could not be read must not cost its devices
     *                 their entries in Home Assistant.
     */
    void enableLeftoverSweep(const String &idPrefix, LeftoverGuard mayClear = nullptr);

    /**
     * @brief Have the publish task look for leftovers now, without publishing
     *
     * For the moment the sub-devices are complete - MQTT may have connected before
     * the lists they come from were read. Nothing happens while MQTT is not connected:
     * the connect brings its own search.
     */
    void requestLeftoverSweep();

    // ========================================================================
    // Registry lock
    // ========================================================================

    /**
     * @brief Scoped lock on the registry of HA objects
     *
     * The registry is everything publishAll() walks: the publish/unpublish
     * callbacks, the main device and the sub-devices with their entities.
     * publishAll() runs in its own task, so adding, removing or modifying
     * those objects from another task has to be serialised with it.
     *
     * HAService takes the lock itself in addSubDevice(), removeSubDevice(),
     * onPublishAll(), onUnpublishAll(), the remove...Callback() functions and
     * the identity setters. Project code takes it explicitly whenever it
     *  - changes a registered device in place (e.g. HADevice::identity()), or
     *  - destroys an object whose callback publishAll() may be running.
     *
     * Lock order: take this lock BEFORE any mutex that a state reader or a
     * publish callback takes (typically the mutex of a StatefulService).
     * publishAll() holds the lock while it calls them; a task that already
     * holds such a mutex and then asks for this lock can deadlock with it.
     * So lock first, then enter the transaction:
     *
     * @code
     * HAService::Lock haLock(_haService);
     * beginTransaction();
     * // add / remove sub-devices, update identities ...
     * endTransaction();
     * @endcode
     *
     * The lock is recursive. publish(), publishConfig() and the state
     * publishers do not need it.
     *
     * Never take it in an MQTT event callback (onConnect, a command or message
     * handler): publishAll() publishes synchronously while holding it, and a
     * synchronous publish cannot complete while the MQTT event task is blocked.
     */
    class Lock
    {
    public:
        explicit Lock(HAService *service) : _service(service)
        {
            if (_service != nullptr)
                _service->lock();
        }
        ~Lock()
        {
            if (_service != nullptr)
                _service->unlock();
        }
        Lock(const Lock &) = delete;
        Lock &operator=(const Lock &) = delete;

    private:
        HAService *_service;
    };

    /** Take the registry lock (recursive). Prefer the scoped Lock. */
    void lock();
    /** Release the registry lock. */
    void unlock();

    // ========================================================================
    // Devices
    // ========================================================================

    /**
     * @brief Access the main (firmware-owning) HADevice.
     *
     * Lazy-created on first access from the current identity fields. Project
     * code registers entities via mainDevice().registerControl/Config/
     * Diagnostic. The HADevice's identity is kept in sync when setDeviceName/
     * setManufacturer/setModel are called subsequently.
     */
    HADevice &mainDevice();

    /**
     * @brief Add a sub-device (e.g., a discovered remote node in a gateway).
     *
     * The HAService takes ownership of the device. If MQTT is already
     * connected, the device's entities are published immediately. Otherwise
     * they are published on the next MQTT (re)connect.
     *
     * The following identity fields are set automatically if not already
     * filled by the caller:
     *   - viaDevice     → set to the main device's ID
     *   - topicNamespace → set to the main device's ID, so the base topic nests
     *                      under it: {prefix}{mainDeviceId}/{subDeviceId}
     *
     * @param device  HADevice to add (ownership transferred)
     * @return Raw pointer valid for the lifetime of this HAService (or until
     *         removeSubDevice() is called). Never null.
     */
    HADevice *addSubDevice(std::unique_ptr<HADevice> device);

    /**
     * @brief Remove a sub-device by its device ID.
     *
     * Calls unpublishAll() on the device (sends empty retained payloads so HA
     * removes the device from its registry) before destroying it.
     *
     * @param deviceId  HADeviceIdentity::id of the device to remove
     * @return true if found and removed, false if no device with that ID exists
     */
    bool removeSubDevice(const String &deviceId);

private:
    PsychicMqttClient *_mqttClient;
    std::function<String()> _statusTopicProvider; ///< MQTT status topic (last will), see setStatusTopicProvider()
    std::function<bool()> _mqttEnabledProvider;   ///< Whether MQTT is switched on, see setMqttEnabledProvider()

    // Device identity
    String _deviceId;
    String _deviceName;
    String _manufacturer;
    String _model;
    String _discoveryPrefix;
    bool _enabled;
    bool _renameEntityIds;

    // Pre-v1.6.0 topic identity, remembered only while it differs from the
    // current one. Empty means "nothing stale to clear". See _purgeLegacyState().
    String _legacyDeviceId;
    String _legacyBaseTopic;
    bool _legacyPurgeArmed{true};

    // v1.6.1 moved the main device's entities to the unique_id prefix "<deviceId>_main". Until that
    // switch is recorded in MAIN_UNIQUE_ID_FILE, every main-device config is cleared once right
    // before it is published again: Home Assistant drops the entity of the old unique_id and builds
    // the entity ID of the new one from device and entity name. See publishConfig().
    static constexpr const char *MAIN_UNIQUE_ID_FILE = "/config/ha-identity.json";
    static constexpr int MAIN_UNIQUE_ID_SCHEME = 1; ///< Value of "main_unique_id_scheme" once switched
    bool _mainUniqueIdSwitchPending{true};
    bool _mainConfigClearingPass{false};

    /// Time Home Assistant gets to drop the cleared entities before they are published anew
    static constexpr uint32_t MAIN_UNIQUE_ID_SWITCH_PAUSE_MS = 3000;

    /// First pass of the unique_id switch: clear every config of the main device, then pause
    void _clearMainDeviceConfigs(const std::vector<CallbackId> &callbackIds);

    /// Read from MAIN_UNIQUE_ID_FILE whether the main device's entities already use their v1.6.1
    /// unique IDs, and which form of sub-device ids the broker holds
    void _loadMainUniqueIdState();

    /// Record the unique_id scheme of the main device and the form of the sub-device ids on the broker
    void _storeIdentityState();

    // Ids of the sub-devices towards Home Assistant (see setOwnSubDeviceIds())
    std::atomic<bool> _subIdsOwn{false};       ///< The form wanted
    std::atomic<bool> _subIdsDecided{true};    ///< false: the broker decides at the next publishAll()
    SubDeviceIdsDecidedCallback _subIdsDecidedCallback;
    std::atomic<bool> _brokerSubIdsOwn{false}; ///< The form of what was published last (stored in MAIN_UNIQUE_ID_FILE)
    std::string _idSuffix;                     ///< "-<unique id of this device>": what an id of its own ends with
    std::vector<std::string> _retireAlso;      ///< Sub-devices removed while the form changes (registry lock)

    /// Sub-devices whose configs of the other form are looked up at once
    static constexpr size_t SUB_ID_SWITCH_CHUNK = 8;
    /// Time the broker gets to deliver the retained configs of such a group ...
    static constexpr uint32_t SUB_ID_SWITCH_FIND_MS = 1500;
    /// ... and once some have come: the time without a further one that ends the wait, and its limit
    static constexpr uint32_t SUB_ID_SWITCH_QUIET_MS = 500;
    static constexpr uint32_t SUB_ID_SWITCH_FIND_MAX_MS = 10000;

    /// The form wanted is not the form on the broker: the entries of the other form are to be cleared
    bool _subIdsChanging() const { return _subIdsOwn.load() != _brokerSubIdsOwn.load(); }

    /// Time the broker gets to send the marker of a probe back, and the step it is waited for in
    static constexpr uint32_t SUB_ID_PROBE_MAX_MS = 10000;
    static constexpr uint32_t SUB_ID_PROBE_STEP_MS = 100;
    std::string _probeTopic;                   ///< The marker of the probe that runs (_sweepMutex)
    std::atomic<bool> _probeAnswered{false};   ///< The marker came back
    void _probeOnMessage(const char *topic);

    /**
     * Settle the form of the sub-device ids by what the broker holds (setSubDeviceIdsUndecided()).
     * @return true when settled; false if the connection was lost meanwhile
     */
    bool _decideSubDeviceIds();

    /// The sub-device a discovery node belongs to: the node without the suffix of an own id
    std::string _subIdOfNode(const std::string &node) const;

    /**
     * Clear the discovery configs of the form the sub-devices no longer use, as far as they
     * point to this device, and give Home Assistant time to drop them.
     * @return true when done (recorded); false if the connection was lost meanwhile
     */
    bool _retireOtherSubDeviceIds();

    // Sub-devices another device publishes as well (see subDeviceConflicts()). The MQTT task
    // notes them under _sweepMutex; the registry lock is never taken there.
    struct Conflict
    {
        std::string id;
        std::string other;
        uint32_t seenMs;
    };
    static constexpr size_t MAX_CONFLICTS = 32;
    std::vector<uint32_t> _watched; ///< Hashes of the watched config topics, sorted
    std::string _watchOwnBase;      ///< "{base topic}/": in every config of this device
    std::vector<Conflict> _conflicts;
    std::atomic<bool> _conflictsUnseen{false};
    static uint32_t _topicHash(const char *topic);
    void _watchOnMessage(const char *topic, const char *payload);
    void _forgetConflict(const String &subDeviceId);
    void _ensureMessageCallback();

    // Publish / unpublish callbacks - keyed by ID for O(n) removal
    using CallbackEntry = std::pair<CallbackId, PublishAllCallback>;
    std::vector<CallbackEntry> _publishCallbacks;
    std::vector<CallbackEntry> _unpublishCallbacks;
    CallbackId _nextCallbackId{0};

    // Main device (lazy-created) and sub-devices
    std::unique_ptr<HADevice> _mainDevice;
    std::vector<std::unique_ptr<HADevice>> _subDevices;

    /** Ensure _mainDevice exists and its identity is synced with current state. */
    void _ensureMainDevice();
    /** Refresh the main device's identity to mirror current HAService state. */
    void _syncMainDeviceIdentity();

    /**
     * Run the callback registered under `id`, if it still is. Holds the registry
     * lock for the duration, so a concurrent deregistration waits for it.
     */
    void _invokeCallback(const std::vector<CallbackEntry> &callbacks, CallbackId id);

    // Persistent publish task (started by begin())
    TaskHandle_t _publishTaskHandle;
    std::atomic<bool> _publishRequested{false}; ///< The task was woken to publish, not only to look for leftovers
    static void _publishTaskImpl(void *param);
    void _publishTask();

    // Leftover sweep (see enableLeftoverSweep). The MQTT task collects under _sweepMutex,
    // the publish task evaluates; the registry lock is never taken in the MQTT task.
    enum class SweepPhase : uint8_t { IDLE, FIND_IDS, FIND_TOPICS };
    String _sweepIdPrefix;
    LeftoverGuard _sweepGuard;
    bool _sweepRegistered = false;                  ///< Message callback registered with the MQTT client
    std::atomic<SweepPhase> _sweepPhase{SweepPhase::IDLE};
    SemaphoreHandle_t _sweepMutex;
    std::string _sweepBase;                         ///< "{base topic}/"
    std::string _sweepConfigPrefix;                 ///< The discovery prefix
    std::string _sweepNamePrefix;                   ///< What the ids of the sub-devices start with
    std::set<std::string> _sweepIds;                ///< FIND_IDS: ids seen; FIND_TOPICS: the leftovers
    std::vector<std::string> _sweepTopics;          ///< FIND_TOPICS: retained topics to clear
    /// Runs after publishAll(). @return true if a publish request ended it early
    bool _sweepLeftovers();
    /// Wait in the publish task. @return true if a publish request arrived meanwhile
    bool _sweepWait(uint32_t ms);
    void _sweepOnMessage(const char *topic, const char *payload, int retain);

    // Serialises the registry (callbacks, main device, sub-devices) between the
    // publish task and the tasks that add, remove or modify HA objects. See Lock.
    SemaphoreHandle_t _registryMutex;

    // Topic subscriptions: the topics registered with the MQTT client (never removed - the client has
    // no API for it) and the handler currently registered for each. Guarded by _topicMutex.
    struct TopicHandler
    {
        uint32_t id;
        MessageHandler handler;
    };
    SemaphoreHandle_t _topicMutex;
    std::set<std::string> _clientTopics;
    std::map<std::string, TopicHandler> _topicHandlers;
    uint32_t _nextSubscriptionId;

    /// Hand a message of a subscribed topic to its current handler (MQTT task)
    void _dispatch(const std::string &topic, char *msgTopic, char *payload, int retain, int qos, bool dup);

    /**
     * @brief Recompute the pre-v1.6.0 topic identity from the display name.
     *
     * Up to v1.5.0 both the namespace and the device ID were slugs of the
     * user-editable display name:
     *   namespace = slugify(deviceName)
     *   deviceId  = slugify(deviceName) + "-" + uniqueId
     *   baseTopic = {prefix}{namespace}/{deviceId}
     *
     * The display name still persists across the upgrade, so the old topics
     * are exactly reproducible - which is what lets the first publish after
     * the upgrade clean them up. Each of the two values is stored only if it
     * actually differs from its current counterpart.
     */
    void _updateLegacyTopicIdentity();

    /**
     * @brief Clear the pre-v1.6.0 counterpart of a state/command topic.
     *
     * Called for every publish that targets the current base topic while the
     * purge is armed; rewrites the topic onto the old base and sends an empty
     * retained payload there so the stale retained tree drains itself.
     */
    void _purgeLegacyState(const String &topic);
};
