/**
 * @file DeferredLog.h
 * @brief Log lines of the packet reception task, printed by another task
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

#include <Arduino.h>
#include <esp32-hal-log.h>

/**
 * The task that receives the radio packets must not print: one log line of 200 characters takes
 * 17 ms on the serial port (measured), and the copies of a frame follow each other 10 ms apart -
 * the two copies after every line were lost. Whatever that task executes logs with DEFER_LOGx
 * instead of ESP_LOGx: the line is formatted into a ring of entries (some microseconds, no
 * allocation) and printed by a task of low priority, with the time and the place it was logged
 * at - it looks like any other line, it only comes a moment later.
 *
 * A ring that is full drops the line (counted): the reception never waits for the output.
 */
namespace DeferredLog
{
    /// Start the printing task. Lines logged before that are printed at once.
    void begin();

    /// Queue a line. Not for interrupt handlers.
    void write(char letter, const char *file, unsigned int line, const char *function, const char *format, ...)
        __attribute__((format(printf, 5, 6)));

    /// Lines dropped because the ring was full
    uint32_t dropped();
}

#if ARDUHAL_LOG_LEVEL >= ARDUHAL_LOG_LEVEL_ERROR
#define DEFER_LOGE(tag, format, ...) DeferredLog::write('E', pathToFileName(__FILE__), __LINE__, __FUNCTION__, "[%s] " format, tag, ##__VA_ARGS__)
#else
#define DEFER_LOGE(tag, format, ...) do {} while (0)
#endif

#if ARDUHAL_LOG_LEVEL >= ARDUHAL_LOG_LEVEL_WARN
#define DEFER_LOGW(tag, format, ...) DeferredLog::write('W', pathToFileName(__FILE__), __LINE__, __FUNCTION__, "[%s] " format, tag, ##__VA_ARGS__)
#else
#define DEFER_LOGW(tag, format, ...) do {} while (0)
#endif

#if ARDUHAL_LOG_LEVEL >= ARDUHAL_LOG_LEVEL_INFO
#define DEFER_LOGI(tag, format, ...) DeferredLog::write('I', pathToFileName(__FILE__), __LINE__, __FUNCTION__, "[%s] " format, tag, ##__VA_ARGS__)
#else
#define DEFER_LOGI(tag, format, ...) do {} while (0)
#endif
