/**
 * @file AlarmBlocker.cpp
 * @brief Implementation of the AlarmBlocker service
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

#include <DeferredLog.h>
#include <AlarmBlocker.h>

AlarmBlocker::AlarmBlocker(ESP32SvelteKit *sveltekit) : _sveltekit(sveltekit),
                                                        _server(sveltekit->getServer()),
                                                        _securityManager(sveltekit->getSecurityManager()),
                                                        _eventSocket(sveltekit->getSocket()),
                                                        _lastLooped(0),
                                                        _isBlocked(false),
                                                        _remainingBlockingTimeMS(0)
{
}

void AlarmBlocker::begin()
{
    _eventSocket->registerEvent(ALARMBLOCKER_EVENT_REMAINING_BLOCK_TIME);
    _sveltekit->addLoopFunction(std::bind(&AlarmBlocker::loop, this));
}

void AlarmBlocker::loop()
{
    uint32_t currentMillis = millis();
    uint32_t timeElapsed = currentMillis - _lastLooped;

    // Process only if enough time has elapsed
    if (timeElapsed < ALARMBLOCKER_LOOP_PERIOD_MS)
        return;
    _lastLooped = currentMillis;

    bool running = false;
    bool expired = false;
    std::vector<uint32_t> stillAlarming;

    beginTransaction();
    if (_isBlocked)
    {
        running = true;
        if (_remainingBlockingTimeMS > timeElapsed)
            _remainingBlockingTimeMS -= timeElapsed;
        else
        {
            expired = true;
            stillAlarming = _stopBlocking();
            ESP_LOGI(TAG, "Alarm blocking ended due to time expiration.");
        }
    }
    endTransaction();

    if (expired)
        _blockingEnded(stillAlarming);
    else if (running)
        _emitRemainingBlockingTime();
}

bool AlarmBlocker::startBlocking(uint32_t seconds, const std::vector<uint32_t> &detectors)
{
    if (seconds == 0 || detectors.empty())
        return false;

    beginTransaction();
    _blocked.clear();
    for (uint32_t sn : detectors)
        _blocked[sn] = false;
    _isBlocked = true;
    _remainingBlockingTimeMS = seconds * 1000; // Convert seconds to milliseconds
    endTransaction();

    ESP_LOGI(TAG, "Alarms of %u smoke detector(s) blocked for %lu seconds.", (unsigned)detectors.size(),
             (unsigned long)seconds);
    _emitRemainingBlockingTime();
    return true;
}

esp_err_t AlarmBlocker::endBlocking()
{
    bool wasBlocked;
    std::vector<uint32_t> stillAlarming;

    beginTransaction();
    wasBlocked = _isBlocked;
    stillAlarming = _stopBlocking();
    endTransaction();

    // Also when no blocking ran: a page that still shows a countdown gets the current state
    _blockingEnded(stillAlarming);
    if (wasBlocked)
        ESP_LOGI(TAG, "Alarm blocking ended by request.");
    return ESP_OK;
}

bool AlarmBlocker::isBlocked()
{
    beginTransaction();
    const bool blocked = _isBlocked;
    endTransaction();
    return blocked;
}

bool AlarmBlocker::blockAlarm(uint32_t detectorSN)
{
    bool blocked = false;
    beginTransaction();
    if (_isBlocked)
    {
        auto it = _blocked.find(detectorSN);
        if (it != _blocked.end())
        {
            it->second = true;
            blocked = true;
        }
    }
    endTransaction();

    if (blocked)
        DEFER_LOGW(TAG, "Alarm of smoke detector %lu blocked - it is raised if it still lasts when the blocking time is over.",
                 (unsigned long)detectorSN);
    return blocked;
}

void AlarmBlocker::alarmEnded(uint32_t detectorSN)
{
    beginTransaction();
    auto it = _blocked.find(detectorSN);
    if (it != _blocked.end() && it->second)
    {
        it->second = false;
        DEFER_LOGI(TAG, "Blocked alarm of smoke detector %lu ended.", (unsigned long)detectorSN);
    }
    endTransaction();
}

std::vector<uint32_t> AlarmBlocker::_stopBlocking()
{
    std::vector<uint32_t> stillAlarming;
    for (const auto &entry : _blocked)
        if (entry.second)
            stillAlarming.push_back(entry.first);
    _blocked.clear();
    _isBlocked = false;
    _remainingBlockingTimeMS = 0;
    return stillAlarming;
}

void AlarmBlocker::_blockingEnded(const std::vector<uint32_t> &stillAlarming)
{
    _emitRemainingBlockingTime();
    if (!stillAlarming.empty())
    {
        ESP_LOGW(TAG, "%u blocked alarm(s) still lasting - raised now.", (unsigned)stillAlarming.size());
        if (_onBlockingEnded)
            _onBlockingEnded(stillAlarming);
    }
}

void AlarmBlocker::_emitRemainingBlockingTime()
{
    // Create JSON object with current blocking status
    JsonDocument jsonDoc;
    JsonObject jsonRoot = jsonDoc.to<JsonObject>();

    beginTransaction();
    jsonRoot["isBlocked"] = _isBlocked;
    jsonRoot["remainingBlockingTimeS"] = _remainingBlockingTimeMS / 1000; // Convert milliseconds to seconds
    jsonRoot["detectors"] = (uint32_t)_blocked.size();
    endTransaction();

    // Send status update via WebSocket - outside the lock: it may wait for a client
    _eventSocket->emitEvent(ALARMBLOCKER_EVENT_REMAINING_BLOCK_TIME, jsonRoot);
}
