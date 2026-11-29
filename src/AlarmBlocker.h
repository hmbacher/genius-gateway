/**
 * @file AlarmBlocker.h
 * @brief AlarmBlocker service for temporarily blocking alarm notifications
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

#pragma once

#include <ESP32SvelteKit.h>
#include <EventSocket.h>
#include <JsonUtils.h>
#include <SecurityManager.h>
#include <PsychicHttp.h>
#include <ThreadSafeService.h>

#include <functional>
#include <map>
#include <vector>

#define ALARMBLOCKER_EVENT_REMAINING_BLOCK_TIME "rem-alarm-block-time" ///< WebSocket event for remaining block time updates
#define ALARMBLOCKER_LOOP_PERIOD_MS 1000                               ///< Loop processing period in milliseconds

/**
 * @brief Blocking time after "End all alarms": the smoke detectors whose alarm was ended are not
 *        alarming again for a while
 *
 * Only the smoke detectors that were alarming when the alarms were ended are blocked - the alarm of
 * any other detector is processed as usual. A blocked detector that starts alarming again is
 * remembered; if its alarm has not ended by the end of the blocking time, it is raised then. A smoke
 * detector announces an alarm start only once, so without that an alarm that lasts would never show.
 */
class AlarmBlocker : public ThreadSafeService
{
public:
    /// Called when the blocking time is over, with the smoke detectors (serial numbers) whose alarm
    /// came in while they were blocked and did not end since. Runs outside the lock.
    using BlockingEndedCallback = std::function<void(const std::vector<uint32_t> &stillAlarming)>;

    AlarmBlocker(ESP32SvelteKit *sveltekit);

    /// Initialize the AlarmBlocker service
    void begin();

    /// Main service loop function
    void loop();

    /**
     * @brief Block the alarms of these smoke detectors for the given time
     *
     * Without detectors nothing is blocked and no blocking time runs.
     *
     * @param seconds   blocking time
     * @param detectors serial numbers of the smoke detectors whose alarm was just ended
     * @return true if a blocking time runs
     */
    bool startBlocking(uint32_t seconds, const std::vector<uint32_t> &detectors);

    /// End the blocking time now - alarms that came in meanwhile and did not end are raised
    esp_err_t endBlocking();

    /// Whether a blocking time runs
    bool isBlocked();

    /**
     * @brief An alarm start of a smoke detector came in
     *
     * @return true if the detector is blocked: the alarm is not raised now but remembered
     */
    bool blockAlarm(uint32_t detectorSN);

    /// An alarm end of a smoke detector came in: a remembered alarm of it is dropped
    void alarmEnded(uint32_t detectorSN);

    /// Set what happens with the alarms remembered during the blocking time once it is over
    void onBlockingEnded(BlockingEndedCallback callback) { _onBlockingEnded = callback; }

private:
    static constexpr const char *TAG = "AlarmBlocker"; ///< Logging tag

    ESP32SvelteKit *_sveltekit;        ///< ESP32SvelteKit framework instance
    PsychicHttpServer *_server;        ///< HTTP server instance
    SecurityManager *_securityManager; ///< Security manager instance
    EventSocket *_eventSocket;         ///< WebSocket event manager

    volatile uint32_t _lastLooped;     ///< Last loop processing time (ms)
    bool _isBlocked;                   ///< Current blocking state
    uint32_t _remainingBlockingTimeMS; ///< Remaining blocking time (ms)
    std::map<uint32_t, bool> _blocked; ///< Blocked smoke detectors (serial) -> an alarm came in meanwhile
    BlockingEndedCallback _onBlockingEnded;

    /// Stop the blocking time (under the lock): the detectors whose remembered alarm is to be raised
    std::vector<uint32_t> _stopBlocking();

    /// Tell the web clients the blocking state - outside the lock, sending may wait for a client
    void _emitRemainingBlockingTime();

    /// After the blocking time ended (outside the lock): event, remembered alarms
    void _blockingEnded(const std::vector<uint32_t> &stillAlarming);
};
