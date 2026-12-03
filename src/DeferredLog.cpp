/**
 * @file DeferredLog.cpp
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

#include <DeferredLog.h>
#include <stdarg.h>
#include "esp_timer.h"
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define DEFERRED_LOG_ENTRIES 16      ///< Lines that can wait for the output
#define DEFERRED_LOG_TEXT 224        ///< Longest line (the rest is cut)
#define DEFERRED_LOG_TASK_STACK 4096 ///< Stack of the printing task
#define DEFERRED_LOG_TASK_PRIORITY 1 ///< Below everything that has work to do

namespace
{
    enum : uint8_t
    {
        ENTRY_FREE = 0,
        ENTRY_WRITING,
        ENTRY_READY
    };

    struct Entry
    {
        volatile uint8_t state;
        char letter;
        uint16_t line;
        uint32_t ms;
        const char *file;
        const char *function;
        char text[DEFERRED_LOG_TEXT];
    };

    Entry *ring = nullptr;
    volatile uint32_t head = 0; ///< Next entry to take (under the lock)
    uint32_t tail = 0;          ///< Next entry to print (printing task only)
    volatile uint32_t droppedLines = 0;
    TaskHandle_t printer = nullptr;
    portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;

    void print(char letter, uint32_t ms, const char *file, unsigned int line, const char *function, const char *text)
    {
        // The colour macros are string literals, or nothing at all without CONFIG_ARDUHAL_LOG_COLORS
        const char *color = letter == 'E' ? "" ARDUHAL_LOG_COLOR_E : letter == 'W' ? "" ARDUHAL_LOG_COLOR_W
                                                                                    : "" ARDUHAL_LOG_COLOR_I;
        log_printf("%s[%6u][%c][%s:%u] %s(): %s" ARDUHAL_LOG_RESET_COLOR "\r\n", color, (unsigned int)ms, letter, file,
                   line, function, text);
    }

    void printTask(void *)
    {
        uint32_t reported = 0;
        for (;;)
        {
            ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(200));
            const uint32_t lost = droppedLines;
            if (lost != reported)
            {
                log_w("%u log lines of the packet reception were dropped - the output did not keep up.",
                      (unsigned int)(lost - reported));
                reported = lost;
            }
            // In the order the lines were logged: an entry that is still being written is waited for
            while (ring[tail % DEFERRED_LOG_ENTRIES].state == ENTRY_READY)
            {
                Entry &entry = ring[tail % DEFERRED_LOG_ENTRIES];
                print(entry.letter, entry.ms, entry.file, entry.line, entry.function, entry.text);
                entry.state = ENTRY_FREE;
                tail++;
            }
        }
    }
}

void DeferredLog::begin()
{
    if (ring != nullptr)
        return;
    Entry *entries = (Entry *)heap_caps_calloc_prefer(DEFERRED_LOG_ENTRIES, sizeof(Entry), 2,
                                                      MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT, MALLOC_CAP_8BIT);
    if (entries == nullptr)
        return; // no memory: the lines are printed at once, as before
    if (xTaskCreate(printTask, "deferred-log", DEFERRED_LOG_TASK_STACK, nullptr, DEFERRED_LOG_TASK_PRIORITY, &printer) != pdPASS)
    {
        free(entries);
        return;
    }
    ring = entries;
}

void DeferredLog::write(char letter, const char *file, unsigned int line, const char *function, const char *format, ...)
{
    va_list arguments;
    va_start(arguments, format);

    if (ring == nullptr)
    {
        // Not started (yet): at once
        char text[DEFERRED_LOG_TEXT];
        vsnprintf(text, sizeof(text), format, arguments);
        va_end(arguments);
        print(letter, (uint32_t)(esp_timer_get_time() / 1000ULL), file, line, function, text);
        return;
    }

    Entry *entry = nullptr;
    portENTER_CRITICAL(&lock);
    Entry &next = ring[head % DEFERRED_LOG_ENTRIES];
    if (next.state == ENTRY_FREE)
    {
        next.state = ENTRY_WRITING;
        head = head + 1;
        entry = &next;
    }
    else
    {
        droppedLines = droppedLines + 1;
    }
    portEXIT_CRITICAL(&lock);

    if (entry != nullptr)
    {
        entry->letter = letter;
        entry->line = (uint16_t)line;
        entry->ms = (uint32_t)(esp_timer_get_time() / 1000ULL);
        entry->file = file;
        entry->function = function;
        vsnprintf(entry->text, sizeof(entry->text), format, arguments);
        entry->state = ENTRY_READY;
        xTaskNotifyGive(printer);
    }
    va_end(arguments);
}

uint32_t DeferredLog::dropped()
{
    return droppedLines;
}
