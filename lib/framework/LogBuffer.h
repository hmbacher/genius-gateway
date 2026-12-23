#pragma once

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
#include <esp_log.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

/// Size of the ring with PSRAM, and without
#ifndef LOG_BUFFER_BYTES
#define LOG_BUFFER_BYTES (64 * 1024)
#endif
#ifndef LOG_BUFFER_BYTES_NO_PSRAM
#define LOG_BUFFER_BYTES_NO_PSRAM (8 * 1024)
#endif

/// The highest level this firmware has lines for: the one it was built with (-D CORE_DEBUG_LEVEL
/// in platformio.ini, 5 = verbose). The lines above it are not in the binary, so the device
/// neither offers nor uses a level above it. At least error: the libraries always have those.
#define LOG_BUILD_MAX_LEVEL (ARDUHAL_LOG_LEVEL < 1 ? 1 : ARDUHAL_LOG_LEVEL > 5 ? 5 : ARDUHAL_LOG_LEVEL)

/// Longest line kept; the rest of a longer one is cut
#ifndef LOG_LINE_MAX
#define LOG_LINE_MAX 256
#endif

/// The newest lines are kept over a restart in this much memory (internal RAM that a restart does not clear)
#ifndef LOG_KEPT_BYTES
#define LOG_KEPT_BYTES 4096
#endif
#define LOG_KEPT_MAGIC 0x4C4F4731

/**
 * Every log line of the firmware - ESP_LOGx and log_x of the application, of the Arduino core and
 * of the ESP-IDF libraries - in a ring in RAM.
 *
 * Needs the build flag USE_ESP_IDF_LOG: only then all of these go through the one output function
 * of the ESP-IDF log, which begin() replaces. Which lines exist at all is decided when the
 * firmware is built (CORE_DEBUG_LEVEL for the application and the core, CONFIG_LOG_MAXIMUM_LEVEL
 * for the libraries); which of them are produced is decided at run time by setLevel() - one level
 * for all of it.
 *
 * Logging is storing, nothing else: the task that logs formats its line and copies it into the
 * ring. It never waits for an output, allocates nothing and prints nothing; a full ring gives up
 * its oldest line. Whoever wants the lines - the serial port, a file, a syslog server, a page -
 * reads them from the ring with a cursor of its own, at its own pace (LogService does). A reader
 * that falls behind loses the lines the ring gave up meanwhile, and is told how many.
 *
 * What is printed around the log - the printf of the ROM, used by the Arduino core for its
 * report at the start and by the ESP-IDF for early and interrupt logs - is taken over from the
 * start of the application on: outside of interrupt handlers it is stored like the other lines
 * (as debug, if a line names no level), and it never waits for the serial port either.
 *
 * The newest lines are stored a second time in memory that survives a restart: the lines right
 * before a crash reached no output, and are there to be read after it (previousRun()).
 *
 * What a line can hold of access tokens (the HTTP server of the ESP-IDF logs every URL and every
 * header at debug level) is replaced by *** before the line reaches the ring.
 */
namespace LogBuffer
{
    /// A line as a reader gets it
    struct Line
    {
        uint32_t seq;            ///< Number of the line, counted from 1 since the start
        uint32_t ms;             ///< Milliseconds since the start when it was logged
        esp_log_level_t level;   ///< ESP_LOG_ERROR ... ESP_LOG_VERBOSE
        uint16_t length;         ///< Characters in text
        char text[LOG_LINE_MAX]; ///< "tag: message", terminated, without level, time and line end
    };

    /// Where a reader is. A new one starts with the oldest line (start()) or behind the newest (end()).
    struct Cursor
    {
        uint32_t seq = 1;    ///< The next line to read
        uint32_t offset = 0; ///< Its place in the ring, valid while the line is still there
        /// Lines before `seq`, by level - by which the reader is told the levels of the lines it missed
        uint32_t passed[6] = {0, 0, 0, 0, 0, 0};
    };

    struct Counters
    {
        uint32_t lines[6];    ///< Lines stored, by level (index = esp_log_level_t)
        uint32_t overwritten; ///< Lines the full ring gave up
        uint32_t fromIsr;     ///< Lines logged in an interrupt handler: not stored
        uint32_t limited;     ///< Lines of a task above its limit: not produced (limitTask)
        uint32_t cut;         ///< Lines longer than LOG_LINE_MAX
    };

    /**
     * Take over the log output and set the level to info. Call it first thing in setup(): what is
     * logged before goes where the ESP-IDF sends it, at the level the libraries were built with.
     * Without memory for the ring nothing changes.
     */
    void begin();

    /// Whether begin() took over the output
    bool active();

    /// The level of the whole firmware: lines above it are not produced
    void setLevel(esp_log_level_t level);
    esp_log_level_t level();

    /**
     * Lines of this task above `highest` are dropped before they are formatted - for a task that
     * must not spend time on the details a library logs on its behalf. For a few tasks, not for all.
     */
    void limitTask(TaskHandle_t task, esp_log_level_t highest);

    /**
     * While one of these exists, the lines of the task that made it are limited the same way, and
     * the limit it had before comes back afterwards. For code that carries the log somewhere:
     * what the libraries log about that very transport would be logged, carried, logged again ...
     */
    class Quiet
    {
    public:
        explicit Quiet(esp_log_level_t highest = ESP_LOG_INFO);
        ~Quiet();
        Quiet(const Quiet &) = delete;
        Quiet &operator=(const Quiet &) = delete;

    private:
        int _slot;
        int _before;
    };

    Cursor start();           ///< At the oldest line in the ring
    Cursor end();             ///< Behind the newest line: only what is logged from now on
    Cursor from(uint32_t seq); ///< At the line with this number, or at the oldest one if that is gone

    /**
     * The next line at the cursor.
     * @param skipped if given: increased by the number of lines the ring gave up before the reader got there
     *                (counted up to `highest` only)
     * @param highest lines above this level are stepped over - without a copy, which is what lets a reader
     *                of a lower level keep up with a ring that is filled with verbose lines
     * @return false if there is no line the reader has not seen
     */
    bool read(Cursor &cursor, Line &line, uint32_t *skipped = nullptr, int highest = ESP_LOG_VERBOSE);

    /// The ring is about to give up the line at the cursor (or did): three quarters of it are newer
    bool closeToLoss(const Cursor &cursor);

    /// Put the cursor back at the line it has just read (and no other): the reader takes it later
    void unread(Cursor &cursor, const Line &line);

    /// Store a line as it is, whatever the level of the firmware - for a reader that has something to tell the others
    void add(esp_log_level_t level, const char *text);

    /**
     * The newest lines of the run before this one, oldest first - there after a restart that did
     * not cut the power (a crash, a watchdog, a restart on request), not after switching on.
     * @param position 0 for the first line; moved on by the call
     */
    bool previousRun(size_t &position, Line &line);
    void dropPreviousRun(); ///< Free them

    /// Number of the newest line stored, 0 if none
    uint32_t newest();

    Counters counters();

    /// Replace what the text holds of access tokens by ***. Returns the new length. (Used by the hook; public for tests.)
    size_t maskSecrets(char *text, size_t length);
}
