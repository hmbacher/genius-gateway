#ifndef DeferredWriter_h
#define DeferredWriter_h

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

#include <Arduino.h>

/**
 * A settings file written by a task of its own.
 *
 * Normally a settings file is written by whoever changed the state, before it goes on. That is
 * wrong for a task that has no time to wait for the flash - a file of some ten kilobytes takes a
 * second, and a task that receives radio packets is deaf meanwhile. Such a task only marks the
 * file as changed (DeferredWriter::markDirty()); the writer task writes it. The rules:
 *
 * - The file is written at the latest `deferredMaxDelayMs` after the FIRST change that is not on
 *   flash yet. Further changes do not push the write back, they are written with it: one write
 *   for many changes, and no change waits longer than the deadline however busy it gets.
 * - A change marked as urgent is written at once - for what must not be lost by a crash a moment
 *   later.
 * - One writer task for all files, with a low priority: between the single flash operations every
 *   other task goes first.
 * - flush() before a restart writes what is pending; disable() drops it (factory reset).
 */
class DeferredWritable
{
public:
    virtual ~DeferredWritable() {}

    /**
     * Write the current state now - called by the writer task, or by flush() from the task that
     * restarts the device.
     *
     * @param why "at once", "deadline" or "restart" - for the log
     */
    virtual bool writeDeferred(const char *why) = 0;

    volatile bool deferredDirty = false;      ///< A change is not on flash yet
    volatile bool deferredUrgent = false;     ///< One of the pending changes does not wait for the deadline
    volatile uint32_t deferredDirtySince = 0; ///< millis() of the first pending change
    uint32_t deferredMaxDelayMs = 5000;       ///< Written at the latest this long after it
};

class DeferredWriter
{
public:
    /// Make a writable known (once). Starts the writer task with the first one.
    static void add(DeferredWritable *writable);

    /// The state of the writable changed. Cheap and for any task: two flags and a notification.
    /// `urgent`: written at once instead of at the deadline.
    static void markDirty(DeferredWritable *writable, bool urgent = false);

    /// Write everything that is pending, from the calling task - before a restart.
    static void flush();

    /// Drop everything that is pending and take no more - before a factory reset deletes the files.
    static void disable();

private:
    static void _task(void *param);
};

#endif // end DeferredWriter_h
