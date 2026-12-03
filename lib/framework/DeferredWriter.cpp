/**
 *   ESP32 SvelteKit
 *
 *   A simple, secure and extensible framework for IoT projects for ESP32 platforms
 *   with responsive Sveltekit front-end built with TailwindCSS and DaisyUI.
 *   https://github.com/theelims/ESP32-sveltekit
 *
 *   Copyright (C) 2018 - 2023 rjwats
 *   Copyright (C) 2023 - 2025 theelims
 *
 *   All Rights Reserved. This software may be modified and distributed under
 *   the terms of the LGPL v3 license. See the LICENSE file for details.
 **/

#include <DeferredWriter.h>
#include <vector>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "freertos/idf_additions.h"
#include "esp_heap_caps.h"

#define DEFERRED_WRITER_STACK 8192
#define DEFERRED_WRITER_PRIORITY 2 // above idle, below everything that has work to do
#define DEFERRED_WRITER_CORE 0

static std::vector<DeferredWritable *> _writables;
static SemaphoreHandle_t _listMutex = nullptr;
static TaskHandle_t _writerTask = nullptr;
static volatile bool _disabled = false;
static volatile bool _writing = false; // the writer task is in the middle of a write

static std::vector<DeferredWritable *> writablesNow()
{
    std::vector<DeferredWritable *> list;
    if (_listMutex != nullptr)
    {
        xSemaphoreTake(_listMutex, portMAX_DELAY);
        list = _writables;
        xSemaphoreGive(_listMutex);
    }
    return list;
}

void DeferredWriter::add(DeferredWritable *writable)
{
    if (_listMutex == nullptr)
    {
        _listMutex = xSemaphoreCreateMutex();
    }

    xSemaphoreTake(_listMutex, portMAX_DELAY);
    bool known = false;
    for (DeferredWritable *w : _writables)
    {
        known = known || (w == writable);
    }
    if (!known)
    {
        _writables.push_back(writable);
    }
    if (_writerTask == nullptr)
    {
        // The stack in internal RAM: a flash operation runs with the cache off, and external RAM
        // is not reachable then.
        xTaskCreatePinnedToCoreWithCaps(_task, "fs-writer", DEFERRED_WRITER_STACK, nullptr, DEFERRED_WRITER_PRIORITY,
                                        &_writerTask, DEFERRED_WRITER_CORE, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    }
    xSemaphoreGive(_listMutex);
}

void DeferredWriter::markDirty(DeferredWritable *writable, bool urgent)
{
    if (_disabled)
    {
        return;
    }
    if (urgent)
    {
        writable->deferredUrgent = true;
    }
    if (!writable->deferredDirty)
    {
        writable->deferredDirtySince = millis();
        writable->deferredDirty = true;
    }
    if (_writerTask != nullptr)
    {
        xTaskNotifyGive(_writerTask);
    }
}

void DeferredWriter::flush()
{
    // A write the writer task is in the middle of has to get through: its file is not marked as
    // changed any more, and a restart now would leave the old file.
    for (int waited = 0; _writing && waited < 30000; waited += 10)
    {
        vTaskDelay(pdMS_TO_TICKS(10));
    }

    for (DeferredWritable *w : writablesNow())
    {
        if (w->deferredDirty)
        {
            // The flags first: a change during the write marks the file again
            w->deferredUrgent = false;
            w->deferredDirty = false;
            w->writeDeferred("restart");
        }
    }
}

void DeferredWriter::disable()
{
    _disabled = true;
    for (DeferredWritable *w : writablesNow())
    {
        w->deferredDirty = false;
        w->deferredUrgent = false;
    }
}

void DeferredWriter::_task(void *param)
{
    for (;;)
    {
        bool wrote = false;
        uint32_t wait = UINT32_MAX;
        for (DeferredWritable *w : writablesNow())
        {
            if (!w->deferredDirty)
            {
                continue;
            }
            // The time is read here, after the flag, and not once for all files: a file that is
            // marked while the one before it is written has a time after the start of this
            // pass, and counted from there its deadline would seem long gone.
            const uint32_t pending = millis() - w->deferredDirtySince;
            const bool urgent = w->deferredUrgent;
            if (urgent || pending >= w->deferredMaxDelayMs)
            {
                _writing = true;
                // The flags first: a change during the write marks the file again
                w->deferredUrgent = false;
                w->deferredDirty = false;
                w->writeDeferred(urgent ? "at once" : "deadline");
                _writing = false;
                wrote = true;
            }
            else if (w->deferredMaxDelayMs - pending < wait)
            {
                wait = w->deferredMaxDelayMs - pending;
            }
        }
        if (wrote)
        {
            continue; // a write takes long: look again before waiting
        }
        ulTaskNotifyTake(pdTRUE, wait == UINT32_MAX ? portMAX_DELAY : pdMS_TO_TICKS(wait));
    }
}
