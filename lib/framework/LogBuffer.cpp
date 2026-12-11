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

#include <LogBuffer.h>
#include <atomic>
#include <stdarg.h>
#include <string.h>
#include "esp_heap_caps.h"
#include "esp_private/cache_utils.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"

// The level of the log is set on the running device, not by the build: every line has to be in
// the firmware, and every line has to take the way through the log of the ESP-IDF. A build with
// other values would look the same and do something else - levels on offer that bring no lines,
// or lines printed by the task that logs them (17 ms for a long one, in the reception task too).
#if !defined(USE_ESP_IDF_LOG)
#error "Build flag -D USE_ESP_IDF_LOG is missing: without it log lines are printed by the task that logs them, past the log buffer. See the L O G block in platformio.ini."
#endif
#if !defined(CORE_DEBUG_LEVEL) || CORE_DEBUG_LEVEL != 5
#error "Build flag -D CORE_DEBUG_LEVEL=5 must stay as it is: the log level is a setting of the running device (System > Log), not of the build. See the L O G block in platformio.ini."
#endif

#define LOG_ENTRY_HEADER 7     ///< length (2), level (1), time in ms (4)
#define LOG_PENDING_SLOTS 4    ///< Tasks that can be in the middle of a line at the same time
#define LOG_LIMITED_TASKS 6

namespace
{
    // The ring holds whole lines, oldest at `tail`. Everything below is guarded by `lock` - a
    // spinlock, held for the copy of one line at most: the task that logs is never made to wait
    // for a reader.
    struct Ring
    {
        uint32_t head, tail, used;
    };
    uint8_t *ring = nullptr;
    size_t ringSize = 0;
    Ring now = {0, 0, 0};
    uint32_t oldestSeq = 1, nextSeq = 1;
    uint32_t stored[6] = {0};
    uint32_t goneOf[6] = {0}; ///< Lines the ring gave up, by level
    uint32_t overwritten = 0, cut = 0;
    portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;

    // A library may write a line in pieces (the WiFi library does: level and tag, then the text,
    // then the line end). The pieces of a task are collected here until its line is complete.
    struct Pending
    {
        TaskHandle_t task;
        uint32_t since;
        uint16_t length;
        char text[LOG_LINE_MAX];
    };
    Pending *pending = nullptr;

    struct Limit
    {
        std::atomic<TaskHandle_t> task{nullptr};
        std::atomic<int> highest{ESP_LOG_VERBOSE};
    };
    Limit limits[LOG_LIMITED_TASKS];

    // The newest lines once more, in memory that a restart without loss of power leaves alone: what
    // was logged right before a crash never reached a file, a server or the serial port.
    struct Kept
    {
        uint32_t magic;
        Ring state;
        uint8_t data[LOG_KEPT_BYTES];
    };
    __NOINIT_ATTR Kept kept; // no initialiser: it would run at every start
    uint8_t *previous = nullptr; ///< What `kept` held when this run started, entry after entry
    size_t previousSize = 0;

    std::atomic<uint32_t> fromIsr{0}, limited{0};
    std::atomic<int> currentLevel{ESP_LOG_INFO};
    bool installed = false;

    inline uint32_t nowMs()
    {
        return (uint32_t)(esp_timer_get_time() / 1000);
    }

    /// The level a format string or a line starts with ("I (1234) tag: ..."), -1 if it does not say
    int levelAt(const char *text, const char **after = nullptr)
    {
        if (text[0] == '\033')
        { // colour first
            const char *m = strchr(text, 'm');
            if (m == nullptr)
                return -1;
            text = m + 1;
        }
        int level;
        switch (text[0])
        {
        case 'E': level = ESP_LOG_ERROR; break;
        case 'W': level = ESP_LOG_WARN; break;
        case 'I': level = ESP_LOG_INFO; break;
        case 'D': level = ESP_LOG_DEBUG; break;
        case 'V': level = ESP_LOG_VERBOSE; break;
        default: return -1;
        }
        if (text[1] != ' ' || text[2] != '(')
            return -1;
        if (after != nullptr)
        {
            const char *close = strchr(text + 3, ')');
            if (close == nullptr)
                return -1;
            *after = close[1] == ' ' ? close + 2 : close + 1;
        }
        return level;
    }

    /// Under the lock: append one line to a ring; a full ring gives up its oldest lines. Returns how many.
    uint32_t push(uint8_t *data, size_t size, Ring &r, int level, uint32_t ms, const char *text, size_t length,
                  uint32_t *goneByLevel = nullptr)
    {
        uint32_t gone = 0;
        while (size - r.used < length + LOG_ENTRY_HEADER)
        {
            size_t old = data[r.tail] | ((size_t)data[(r.tail + 1) % size] << 8);
            if (goneByLevel != nullptr)
                goneByLevel[data[(r.tail + 2) % size] % 6]++;
            r.tail = (r.tail + LOG_ENTRY_HEADER + old) % size;
            r.used -= LOG_ENTRY_HEADER + old;
            gone++;
        }
        const uint8_t header[LOG_ENTRY_HEADER] = {(uint8_t)(length & 0xFF), (uint8_t)(length >> 8), (uint8_t)level, (uint8_t)(ms & 0xFF),
                                                  (uint8_t)((ms >> 8) & 0xFF), (uint8_t)((ms >> 16) & 0xFF), (uint8_t)(ms >> 24)};
        for (uint8_t byte : header)
        {
            data[r.head] = byte;
            r.head = r.head + 1 == size ? 0 : r.head + 1;
        }
        const size_t first = size - r.head < length ? size - r.head : length;
        memcpy(data + r.head, text, first);
        memcpy(data, text + first, length - first);
        r.head = (r.head + length) % size;
        r.used += length + LOG_ENTRY_HEADER;
        return gone;
    }

    /// Under the lock: store one complete line
    void store(int level, uint32_t ms, const char *text, size_t length, bool keep = true)
    {
        const uint32_t gone = push(ring, ringSize, now, level, ms, text, length, goneOf);
        oldestSeq += gone;
        overwritten += gone;
        nextSeq++;
        stored[level]++;
        if (keep)
            push(kept.data, sizeof(kept.data), kept.state, level, ms, text, length);
    }

    /// Whether `kept` holds lines as push() leaves them - after a loss of power it holds anything
    bool keptIsSound()
    {
        const Ring &r = kept.state;
        const size_t size = sizeof(kept.data);
        if (kept.magic != LOG_KEPT_MAGIC || r.head >= size || r.tail >= size || r.used > size || (r.tail + r.used) % size != r.head)
            return false;
        size_t at = r.tail, left = r.used;
        while (left > 0)
        {
            if (left < LOG_ENTRY_HEADER)
                return false;
            const size_t length = kept.data[at] | ((size_t)kept.data[(at + 1) % size] << 8);
            const uint8_t level = kept.data[(at + 2) % size];
            if (length == 0 || length >= LOG_LINE_MAX || level < ESP_LOG_ERROR || level > ESP_LOG_VERBOSE || LOG_ENTRY_HEADER + length > left)
                return false;
            at = (at + LOG_ENTRY_HEADER + length) % size;
            left -= LOG_ENTRY_HEADER + length;
        }
        return true;
    }

    /// The header of the entry at `at`; returns the place of its text
    size_t entryAt(const uint8_t *data, size_t size, size_t at, LogBuffer::Line &line)
    {
        uint8_t header[LOG_ENTRY_HEADER];
        for (uint8_t &byte : header)
        {
            byte = data[at];
            at = at + 1 == size ? 0 : at + 1;
        }
        line.length = header[0] | ((uint16_t)header[1] << 8);
        line.level = (esp_log_level_t)header[2];
        line.ms = header[3] | ((uint32_t)header[4] << 8) | ((uint32_t)header[5] << 16) | ((uint32_t)header[6] << 24);
        return at;
    }

    /// A complete line as the log wrote it -> level, text without level, time, colour and line end
    void commit(char *line, size_t length, bool locked, int levelIfNotSaid = ESP_LOG_INFO)
    {
        while (length > 0 && (line[length - 1] == '\n' || line[length - 1] == '\r'))
            length--;
        if (length >= 4 && memcmp(line + length - 4, "\033[0m", 4) == 0)
            length -= 4; // colour reset at the end
        line[length] = 0;
        const char *text = line;
        int level = levelAt(line, &text);
        if (level < 0)
        { // not written by ESP_LOGx: keep it as it is
            level = levelIfNotSaid;
            text = line;
        }
        if (level > currentLevel.load(std::memory_order_relaxed))
            return; // only possible for what did not pass the level check of the log itself
        length -= text - line;
        length = LogBuffer::maskSecrets((char *)text, length);
        if (length == 0)
            return;
        const uint32_t ms = nowMs();
        if (!locked)
            portENTER_CRITICAL(&lock);
        store(level, ms, text, length);
        if (!locked)
            portEXIT_CRITICAL(&lock);
    }

    int hook(const char *format, va_list args)
    {
        if (xPortInIsrContext())
        {
            fromIsr++;
            return 0;
        }
        const TaskHandle_t task = xTaskGetCurrentTaskHandle();
        for (Limit &limit : limits)
        {
            if (limit.task.load(std::memory_order_relaxed) == task)
            {
                if (levelAt(format) > limit.highest.load(std::memory_order_relaxed))
                {
                    limited++;
                    return 0;
                }
                break;
            }
        }

        char piece[LOG_LINE_MAX];
        int length = vsnprintf(piece, sizeof(piece), format, args);
        if (length <= 0)
            return 0;
        const int wanted = length;
        bool wasCut = false;
        if (length >= LOG_LINE_MAX)
        {
            length = LOG_LINE_MAX - 1;
            piece[length - 1] = '\n'; // a cut line is complete all the same
            wasCut = true;
        }
        const bool complete = piece[length - 1] == '\n';

        // The usual case: a whole line in one piece, and no earlier piece of this task waiting
        bool waiting = false;
        if (pending != nullptr)
        {
            for (int i = 0; i < LOG_PENDING_SLOTS; i++)
                waiting = waiting || pending[i].task == task; // unlocked look: only this task sets its own slot
        }
        if (complete && !waiting)
        {
            commit(piece, length, false);
            if (wasCut)
            {
                portENTER_CRITICAL(&lock);
                cut++;
                portEXIT_CRITICAL(&lock);
            }
            return wanted;
        }
        if (pending == nullptr)
            return wanted; // no place to collect pieces: the piece is lost

        static char finished[LOG_LINE_MAX]; // under the lock
        portENTER_CRITICAL(&lock);
        Pending *slot = nullptr, *free = nullptr, *oldest = &pending[0];
        for (int i = 0; i < LOG_PENDING_SLOTS; i++)
        {
            if (pending[i].task == task)
                slot = &pending[i];
            else if (pending[i].task == nullptr)
                free = &pending[i];
            if (pending[i].since < oldest->since)
                oldest = &pending[i];
        }
        if (slot == nullptr)
        {
            slot = free;
            if (slot == nullptr)
            { // all slots taken: the line that waits longest is stored as far as it got
                slot = oldest;
                memcpy(finished, slot->text, slot->length);
                commit(finished, slot->length, true);
            }
            slot->task = task;
            slot->since = nowMs();
            slot->length = 0;
        }
        size_t room = LOG_LINE_MAX - 1 - slot->length;
        if ((size_t)length > room)
        {
            length = room;
            cut++;
        }
        memcpy(slot->text + slot->length, piece, length);
        slot->length += length;
        if (complete || slot->length >= LOG_LINE_MAX - 1)
        {
            memcpy(finished, slot->text, slot->length);
            commit(finished, slot->length, true);
            slot->task = nullptr;
            slot->length = 0;
        }
        portEXIT_CRITICAL(&lock);
        return wanted;
    }

    // What goes around the log: the printf of the ROM, used by the Arduino core (log_printf) and
    // by the ESP-IDF for its early and interrupt logs. Sent to the USB port directly, a character
    // waits for a reader. It is collected into lines here instead and stored like any other: by
    // its level if the line says one, as debug otherwise.
    char rawLine[LOG_LINE_MAX]; // under the lock
    size_t rawLength = 0;

    void rawStore(char c)
    {
        portENTER_CRITICAL(&lock);
        if (c == '\n' || rawLength >= LOG_LINE_MAX - 1)
        {
            if (rawLength > 0 && ring != nullptr)
                commit(rawLine, rawLength, true, ESP_LOG_DEBUG);
            rawLength = 0;
        }
        if (c != '\n' && c != '\r')
            rawLine[rawLength++] = c;
        portEXIT_CRITICAL(&lock);
    }

    // In RAM, and nothing but RAM is touched before the checks: this is also called in interrupt
    // handlers and while the flash is written, where code and data outside the RAM are out of reach
    void IRAM_ATTR rawChar(char c)
    {
        if (xPortInIsrContext() || !spi_flash_cache_enabled())
            return;
        rawStore(c);
    }

    void takeOverRawOutput()
    {
        esp_rom_install_channel_putc(1, rawChar);
        esp_rom_install_channel_putc(2, nullptr);
    }

    // As early as code of the application runs at all, for whatever prints before setup()
    __attribute__((constructor)) void takeOverRawOutputAtStart()
    {
        takeOverRawOutput();
    }

    inline bool tokenChar(char c)
    {
        return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-' || c == '_' || c == '.' ||
               c == '+' || c == '/' || c == '=' || c == '%';
    }

    /// Replace the token that starts at text[from] by ***; returns the new length
    size_t blank(char *text, size_t length, size_t from)
    {
        size_t to = from;
        while (to < length && tokenChar(text[to]))
            to++;
        if (to - from <= 3)
            return length;
        memcpy(text + from, "***", 3);
        memmove(text + from + 3, text + to, length - to);
        length -= to - from - 3;
        text[length] = 0;
        return length;
    }

    /// Replace everything from text[from] to the end of the line by ***; returns the new length
    size_t blankRest(char *text, size_t length, size_t from)
    {
        if (from >= length)
            return length;
        if (length - from < 3) // no room is taken for granted behind the line
        {
            memset(text + from, '*', length - from);
            return length;
        }
        memcpy(text + from, "***", 3);
        text[from + 3] = 0;
        return from + 3;
    }

    inline bool hexDumpChar(char c)
    {
        return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || c == ' ';
    }
}

size_t LogBuffer::maskSecrets(char *text, size_t length)
{
    text[length] = 0;

    // Lines that show data of a request as it came in, whatever it is. The HTTP server logs the
    // address and the values of the headers in the pieces it read them in (128 bytes): a piece
    // may start in the middle of a token, with nothing in front of it to recognise it by. So
    // these are not shown at all - the names of the headers and the whole address (below) are.
    // The same for what the HTTP and WebSocket clients of the ESP-IDF log of a login.
    static const char *const restIsData[] = {"processing value = ", "processing url = ", "uthorization: ", "auth_response=",
                                             "UNAUTHORIZED: "};
    for (const char *marker : restIsData)
    {
        const char *found = strstr(text, marker);
        if (found != nullptr)
            length = blankRest(text, length, found + strlen(marker) - text);
    }

    // The body of a request nobody read (refused, or no such address) is dumped byte by byte by
    // the HTTP server - with the password in it, if the request was to set one
    static const char dumpedBy[] = "httpd_parse: ";
    if (strncmp(text, dumpedBy, sizeof(dumpedBy) - 1) == 0)
    {
        size_t at = sizeof(dumpedBy) - 1;
        while (at < length && hexDumpChar(text[at]))
            at++;
        if (at == length && length - (sizeof(dumpedBy) - 1) >= 2)
            length = blankRest(text, length, sizeof(dumpedBy) - 1);
    }

    // What carries an access token, wherever a line shows it: the URL parameter of the WebSocket
    // connections, the Authorization header, and a JSON Web Token as such (three parts of
    // base64url, the first of them always starts with "eyJ").
    static const char *const before[] = {"access_token=", "Bearer ", "bearer "};
    for (const char *marker : before)
    {
        char *found = text;
        while ((found = strstr(found, marker)) != nullptr)
        {
            found += strlen(marker);
            length = blank(text, length, found - text);
        }
    }
    char *found = text;
    while ((found = strstr(found, "eyJ")) != nullptr)
    {
        const size_t from = found - text;
        size_t to = from;
        int dots = 0;
        while (to < length && tokenChar(text[to]))
            dots += text[to++] == '.';
        if (dots >= 1 && to - from >= 20)
            length = blank(text, length, from);
        found += 3;
        if ((size_t)(found - text) > length)
            break;
    }
    return length;
}

// The chip report of the Arduino core, replaced by nothing. The core prints it before and after
// setup() once debug lines are compiled in (CORE_DEBUG_LEVEL >= 4), and for that it switches the
// printf of the ROM to the USB port by itself. There every character waits 100 ms for a reader once
// the port's buffer is full: plugged into a computer with no program reading the port, the start
// took three minutes. These two definitions are linked in place of the core's (its
// chip-debug-report.cpp is then left out of the firmware; if it ever were linked as well, the
// build would stop with a duplicate definition instead of going wrong unnoticed).
void printBeforeSetupInfo(void)
{
}

void printAfterSetupInfo(void)
{
}

void LogBuffer::begin()
{
    if (installed)
        return;
    takeOverRawOutput(); // again: whatever was set up since the start may have installed its own
    const size_t size = psramFound() ? LOG_BUFFER_BYTES : LOG_BUFFER_BYTES_NO_PSRAM;
    ring = (uint8_t *)heap_caps_malloc_prefer(size, 2, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT, MALLOC_CAP_8BIT);
    if (ring == nullptr)
        return;
    ringSize = size;
    pending = (Pending *)heap_caps_calloc_prefer(LOG_PENDING_SLOTS, sizeof(Pending), 2, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT,
                                                 MALLOC_CAP_8BIT);
    if (keptIsSound() && kept.state.used > 0)
    { // the lines of the last run, in one piece
        previous = (uint8_t *)heap_caps_malloc_prefer(kept.state.used, 2, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT, MALLOC_CAP_8BIT);
        if (previous != nullptr)
        {
            const size_t size = sizeof(kept.data);
            const size_t first = size - kept.state.tail < kept.state.used ? size - kept.state.tail : kept.state.used;
            memcpy(previous, kept.data + kept.state.tail, first);
            memcpy(previous + first, kept.data, kept.state.used - first);
            previousSize = kept.state.used;
        }
    }
    kept.state = {0, 0, 0};
    kept.magic = LOG_KEPT_MAGIC;
    installed = true;
    esp_log_set_vprintf(hook);
    setLevel(ESP_LOG_INFO);
}

bool LogBuffer::active()
{
    return installed;
}

void LogBuffer::setLevel(esp_log_level_t level)
{
    currentLevel = level;
    // "*" also clears every level that was set for a single tag: one level for all of it
    esp_log_level_set("*", level);
}

esp_log_level_t LogBuffer::level()
{
    return (esp_log_level_t)currentLevel.load();
}

void LogBuffer::limitTask(TaskHandle_t task, esp_log_level_t highest)
{
    for (Limit &limit : limits)
    {
        if (limit.task.load() == task)
        {
            limit.highest = highest;
            return;
        }
    }
    for (Limit &limit : limits)
    {
        TaskHandle_t none = nullptr;
        if (limit.task.compare_exchange_strong(none, task))
        {
            limit.highest = highest;
            return;
        }
    }
}

LogBuffer::Quiet::Quiet(esp_log_level_t highest) : _slot(-1), _before(-1)
{
    const TaskHandle_t task = xTaskGetCurrentTaskHandle();
    for (int i = 0; i < LOG_LIMITED_TASKS; i++)
    {
        if (limits[i].task.load() == task)
        { // limited already: only ever further down
            _slot = i;
            _before = limits[i].highest.load();
            if (highest < _before)
                limits[i].highest = highest;
            return;
        }
    }
    for (int i = 0; i < LOG_LIMITED_TASKS; i++)
    {
        TaskHandle_t none = nullptr;
        if (limits[i].task.compare_exchange_strong(none, task))
        {
            limits[i].highest = highest;
            _slot = i;
            return;
        }
    }
    // no slot free: this task logs as before
}

LogBuffer::Quiet::~Quiet()
{
    if (_slot < 0)
        return;
    if (_before >= 0)
        limits[_slot].highest = _before;
    else
    {
        limits[_slot].task = nullptr;
        limits[_slot].highest = ESP_LOG_VERBOSE; // what the next owner starts with
    }
}

LogBuffer::Cursor LogBuffer::start()
{
    Cursor cursor;
    portENTER_CRITICAL(&lock);
    cursor.seq = oldestSeq;
    cursor.offset = now.tail;
    memcpy(cursor.passed, goneOf, sizeof(cursor.passed));
    portEXIT_CRITICAL(&lock);
    return cursor;
}

LogBuffer::Cursor LogBuffer::from(uint32_t seq)
{
    Cursor cursor = start();
    if (ring == nullptr)
        return cursor;
    // Step over the lines before it - a few at a time, so that no task waits long for the lock
    bool there = false;
    while (!there)
    {
        portENTER_CRITICAL(&lock);
        if (cursor.seq < oldestSeq)
        {
            cursor.seq = oldestSeq;
            cursor.offset = now.tail;
            memcpy(cursor.passed, goneOf, sizeof(cursor.passed));
        }
        for (int i = 0; i < 16 && cursor.seq < seq && cursor.seq < nextSeq; i++)
        {
            const size_t length = ring[cursor.offset] | ((size_t)ring[(cursor.offset + 1) % ringSize] << 8);
            cursor.passed[ring[(cursor.offset + 2) % ringSize] % 6]++;
            cursor.offset = (cursor.offset + LOG_ENTRY_HEADER + length) % ringSize;
            cursor.seq++;
        }
        there = cursor.seq >= seq || cursor.seq >= nextSeq;
        portEXIT_CRITICAL(&lock);
    }
    return cursor;
}

void LogBuffer::unread(Cursor &cursor, const Line &line)
{
    if (ring == nullptr || cursor.seq != line.seq + 1)
        return;
    cursor.offset = (cursor.offset + ringSize - (LOG_ENTRY_HEADER + line.length) % ringSize) % ringSize;
    cursor.seq = line.seq;
    cursor.passed[line.level % 6]--;
}

LogBuffer::Cursor LogBuffer::end()
{
    Cursor cursor;
    portENTER_CRITICAL(&lock);
    cursor.seq = nextSeq;
    cursor.offset = now.head;
    memcpy(cursor.passed, stored, sizeof(cursor.passed));
    portEXIT_CRITICAL(&lock);
    return cursor;
}

bool LogBuffer::read(Cursor &cursor, Line &line, uint32_t *skipped, int highest)
{
    if (ring == nullptr)
        return false;
    for (;;)
    {
        bool got = false;
        portENTER_CRITICAL(&lock);
        if (cursor.seq < oldestSeq)
        { // the ring gave up what this reader had not read yet: what it gave up since the reader's line
            if (skipped != nullptr)
                for (int level = ESP_LOG_ERROR; level <= highest && level <= ESP_LOG_VERBOSE; level++)
                    if (goneOf[level] > cursor.passed[level])
                        *skipped += goneOf[level] - cursor.passed[level];
            memcpy(cursor.passed, goneOf, sizeof(cursor.passed));
            cursor.seq = oldestSeq;
            cursor.offset = now.tail;
        }
        else if (cursor.seq > nextSeq)
        { // a cursor from before a restart of the numbering: from the oldest line on
            memcpy(cursor.passed, goneOf, sizeof(cursor.passed));
            cursor.seq = oldestSeq;
            cursor.offset = now.tail;
        }
        // A few lines above the level are stepped over per turn: no task waits long for the lock
        for (int i = 0; i < 16 && !got && cursor.seq < nextSeq; i++)
        {
            const size_t at = entryAt(ring, ringSize, cursor.offset, line);
            const size_t length = line.length;
            if (line.level <= highest)
            {
                line.seq = cursor.seq;
                const size_t first = ringSize - at < length ? ringSize - at : length;
                memcpy(line.text, ring + at, first);
                memcpy(line.text + first, ring, length - first);
                line.text[length] = 0;
                got = true;
            }
            cursor.passed[line.level % 6]++;
            cursor.offset = (at + length) % ringSize;
            cursor.seq++;
        }
        const bool more = cursor.seq < nextSeq;
        portEXIT_CRITICAL(&lock);
        if (got || !more)
            return got;
    }
}

bool LogBuffer::closeToLoss(const Cursor &cursor)
{
    if (ring == nullptr)
        return false;
    portENTER_CRITICAL(&lock);
    bool close = cursor.seq < oldestSeq;
    if (!close && cursor.seq < nextSeq)
    {
        const size_t newer = (now.head + ringSize - cursor.offset) % ringSize; // 0: the whole ring
        close = newer == 0 || newer > ringSize / 4 * 3;
    }
    portEXIT_CRITICAL(&lock);
    return close;
}

void LogBuffer::add(esp_log_level_t level, const char *text)
{
    if (ring == nullptr || level < ESP_LOG_ERROR || level > ESP_LOG_VERBOSE)
        return;
    const size_t length = strnlen(text, LOG_LINE_MAX - 1);
    if (length == 0)
        return;
    const uint32_t ms = nowMs();
    portENTER_CRITICAL(&lock);
    store(level, ms, text, length, false);
    portEXIT_CRITICAL(&lock);
}

bool LogBuffer::previousRun(size_t &position, Line &line)
{
    if (previous == nullptr || position + LOG_ENTRY_HEADER > previousSize)
        return false;
    const size_t at = entryAt(previous, previousSize + 1, position, line); // + 1: never wraps
    if (line.length >= LOG_LINE_MAX || at + line.length > previousSize)
        return false;
    memcpy(line.text, previous + at, line.length);
    line.text[line.length] = 0;
    line.seq = 0;
    position = at + line.length;
    return true;
}

void LogBuffer::dropPreviousRun()
{
    heap_caps_free(previous);
    previous = nullptr;
    previousSize = 0;
}

uint32_t LogBuffer::newest()
{
    portENTER_CRITICAL(&lock);
    const uint32_t seq = nextSeq - 1;
    portEXIT_CRITICAL(&lock);
    return seq;
}

LogBuffer::Counters LogBuffer::counters()
{
    Counters counters;
    portENTER_CRITICAL(&lock);
    memcpy(counters.lines, stored, sizeof(stored));
    counters.overwritten = overwritten;
    counters.cut = cut;
    portEXIT_CRITICAL(&lock);
    counters.fromIsr = fromIsr;
    counters.limited = limited;
    return counters;
}
