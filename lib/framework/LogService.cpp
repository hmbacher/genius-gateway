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

#include <LogService.h>
#include <ESPFS.h>
#include <WiFi.h>
#include <lwip/sockets.h>
#include <errno.h>
#include <memory>
#include <sys/time.h>
#include "esp_heap_caps.h"
#include "esp_system.h"
#include "esp_timer.h"

#define LOG_LINES_PER_PASS 300      ///< Then the task pauses, whatever is waiting
#define LOG_LINES_PER_EVENT 40      ///< Lines sent to the web interface in one event
#define LOG_READ_LINES 200          ///< Lines one GET /rest/log returns at most ...
#define LOG_READ_BYTES 24000        ///< ... and characters
#define LOG_FILE_COUNT_BYTES 8192   ///< Of the files a start found, the task counts the lines of this much per pass
#define LOG_SYSLOG_RETRY_MS 30000   ///< A server name that was not found is looked up again after this
#define LOG_SYSLOG_REFRESH_MS 600000 ///< ... and one that was found, in case its address changed
#define LOG_SYSLOG_LINES_PER_PASS 100 ///< Datagrams sent in one go, then the task pauses
#define LOG_SYSLOG_FIRST_MS 300     ///< After the first datagram the network looks for the server: the next ones wait this long

static const char *TAG = "log";

namespace
{
    const char LETTERS[] = "?EWIDV";

    inline char letterOf(int level)
    {
        return level >= ESP_LOG_ERROR && level <= ESP_LOG_VERBOSE ? LETTERS[level] : '?';
    }

    inline int levelOfLetter(char letter)
    {
        switch (letter)
        {
        case 'E': return ESP_LOG_ERROR;
        case 'W': return ESP_LOG_WARN;
        case 'D': return ESP_LOG_DEBUG;
        case 'V': return ESP_LOG_VERBOSE;
        default: return ESP_LOG_INFO;
        }
    }

    inline uint32_t nowMs()
    {
        return (uint32_t)(esp_timer_get_time() / 1000);
    }

    /// The time of day a line was logged at, in milliseconds since 1970 - 0 while the clock is not set
    int64_t wallClockMs(uint32_t lineMs)
    {
        struct timeval now;
        gettimeofday(&now, nullptr);
        if (now.tv_sec < 1600000000)
            return 0;
        const uint32_t ago = nowMs() - lineMs;
        return (int64_t)now.tv_sec * 1000 + now.tv_usec / 1000 - ago;
    }

    /// "2026-12-11 10:31:48.123" (local time), or "+12.345" - seconds since the start - while the clock is not set
    void localStamp(uint32_t lineMs, char *out, size_t size)
    {
        const int64_t wall = wallClockMs(lineMs);
        if (wall == 0)
        {
            snprintf(out, size, "+%lu.%03lu", (unsigned long)(lineMs / 1000), (unsigned long)(lineMs % 1000));
            return;
        }
        const time_t seconds = wall / 1000;
        struct tm parts;
        localtime_r(&seconds, &parts);
        const size_t length = strftime(out, size, "%Y-%m-%d %H:%M:%S", &parts);
        snprintf(out + length, size - length, ".%03d", (int)(wall % 1000));
    }

    /// What is not text a browser, a file viewer or a syslog server can take becomes '?': control characters and broken UTF-8
    void makePrintable(char *text)
    {
        uint8_t *at = (uint8_t *)text;
        while (*at)
        {
            if (*at < 0x80)
            {
                if (*at < 0x20 && *at != '\t')
                    *at = '?';
                at++;
                continue;
            }
            int more = (*at & 0xE0) == 0xC0 ? 1 : (*at & 0xF0) == 0xE0 ? 2 : (*at & 0xF8) == 0xF0 ? 3 : -1;
            bool sound = more > 0 && !(*at == 0xC0 || *at == 0xC1);
            for (int i = 1; sound && i <= more; i++)
                sound = (at[i] & 0xC0) == 0x80;
            if (sound)
                at += more + 1;
            else
                *at++ = '?';
        }
    }

    const char *resetReasonName(esp_reset_reason_t reason)
    {
        switch (reason)
        {
        case ESP_RST_PANIC: return "crash";
        case ESP_RST_INT_WDT: return "interrupt watchdog";
        case ESP_RST_TASK_WDT: return "task watchdog";
        case ESP_RST_WDT: return "watchdog";
        case ESP_RST_BROWNOUT: return "supply voltage too low";
        default: return "unknown reason";
        }
    }

    /// Drops the lines above a level from a text of lines that start with the letter of their level, piece by piece
    struct LevelFilter
    {
        int allowed;
        bool atLineStart = true;
        bool keep = true;

        size_t apply(char *data, size_t length)
        {
            if (allowed >= ESP_LOG_VERBOSE)
                return length;
            size_t out = 0;
            for (size_t i = 0; i < length; i++)
            {
                const char c = data[i];
                if (atLineStart)
                {
                    keep = levelOfLetter(c) <= allowed;
                    atLineStart = false;
                }
                if (keep)
                    data[out++] = c;
                if (c == '\n')
                    atLineStart = true;
            }
            return out;
        }
    };

    struct Take
    {
        explicit Take(SemaphoreHandle_t mutex) : _mutex(mutex) { xSemaphoreTake(_mutex, portMAX_DELAY); }
        ~Take() { xSemaphoreGive(_mutex); }
        SemaphoreHandle_t _mutex;
    };
}

void LogSettings::read(LogSettings &settings, JsonObject &root)
{
    root["level"] = settings.level;
    root["serial_level"] = settings.serialLevel;
    root["file_level"] = settings.fileLevel;
    root["syslog_level"] = settings.syslogLevel;
    root["syslog_host"] = settings.syslogHost;
    root["syslog_port"] = settings.syslogPort;
    root["guest_level"] = settings.guestLevel;
    root["max_level"] = LOG_BUILD_MAX_LEVEL; // read only: the highest level the firmware was built with
}

StateUpdateResult LogSettings::update(JsonObject &root, LogSettings &settings, const String &originId)
{
    const int level = root["level"] | FACTORY_LOG_LEVEL;
    const int serialLevel = root["serial_level"] | FACTORY_LOG_SERIAL_LEVEL;
    const int fileLevel = root["file_level"] | FACTORY_LOG_FILE_LEVEL;
    const int syslogLevel = root["syslog_level"] | FACTORY_LOG_SYSLOG_LEVEL;
    const int guestLevel = root["guest_level"] | FACTORY_LOG_GUEST_LEVEL;
    const long syslogPort = root["syslog_port"] | (long)FACTORY_LOG_SYSLOG_PORT;
    String syslogHost = root["syslog_host"] | FACTORY_LOG_SYSLOG_HOST;
    syslogHost.trim();

    auto within = [](int value, int lowest, int highest)
    { return value >= lowest && value <= highest; };
    if (!within(level, ESP_LOG_ERROR, ESP_LOG_VERBOSE) || !within(serialLevel, 0, ESP_LOG_VERBOSE) ||
        !within(fileLevel, 0, ESP_LOG_VERBOSE) || !within(syslogLevel, 0, ESP_LOG_VERBOSE) ||
        !within(guestLevel, 0, ESP_LOG_VERBOSE) || syslogPort < 1 || syslogPort > 65535 || syslogHost.length() > 253 ||
        syslogHost.indexOf(' ') >= 0)
    {
        return StateUpdateResult::ERROR;
    }
    if (syslogLevel > 0 && syslogHost.isEmpty())
    {
        return StateUpdateResult::ERROR; // a server to send to is part of switching it on
    }

    // A level this firmware has no lines for (built with a lower CORE_DEBUG_LEVEL) becomes the
    // highest it has - also for settings saved by another build. The answer says what was stored.
    auto built = [](int value)
    { return value > LOG_BUILD_MAX_LEVEL ? LOG_BUILD_MAX_LEVEL : value; };
    settings.level = built(level);
    settings.serialLevel = built(serialLevel);
    settings.fileLevel = built(fileLevel);
    settings.syslogLevel = built(syslogLevel);
    settings.syslogHost = syslogHost;
    settings.syslogPort = syslogPort;
    settings.guestLevel = built(guestLevel);
    return StateUpdateResult::CHANGED;
}

LogService::LogService(PsychicHttpServer *server, FS *fs, SecurityManager *securityManager, EventSocket *socket)
    : _server(server),
      _fs(fs),
      _securityManager(securityManager),
      _socket(socket),
      _httpEndpoint(LogSettings::read, LogSettings::update, this, server, LOG_SETTINGS_PATH, securityManager, AuthenticationPredicates::IS_ADMIN),
      _fsPersistence(LogSettings::read, LogSettings::update, this, fs, LOG_SETTINGS_FILE)
{
    _blockMutex = xSemaphoreCreateMutex();
    _filesMutex = xSemaphoreCreateMutex();
    addUpdateHandler([&](const String &originId)
                     { applySettings(); },
                     false);
}

void LogService::begin()
{
    _fsPersistence.readFromFS();
    applySettings();

    _block = (char *)heap_caps_malloc_prefer(LOG_FILE_BLOCK_BYTES, 2, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT, MALLOC_CAP_8BIT);
    _writing = (char *)heap_caps_malloc_prefer(LOG_FILE_BLOCK_BYTES, 2, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT, MALLOC_CAP_8BIT);
    scanFiles();
    deferredMaxDelayMs = LOG_FILE_MAX_DELAY_MS;
    DeferredWriter::add(this);

    if (!LogBuffer::active())
    {
        ESP_LOGW(TAG, "The log is not captured (LogBuffer::begin() not called or no memory): no log in files, by syslog or in the web interface");
        return;
    }
    // The lowest priority there is above idle: whoever has something to do goes first
    xTaskCreatePinnedToCore(_taskEntry, "log", 6144, this, 1, &_taskHandle, ESP32SVELTEKIT_RUNNING_CORE);
}

void LogService::beginEndpoints()
{
    _httpEndpoint.begin();
    _server->on(LOG_READ_PATH, HTTP_GET,
                _securityManager->wrapRequest(std::bind(&LogService::handleRead, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_AUTHENTICATED));
    _server->on(LOG_STATUS_PATH, HTTP_GET,
                _securityManager->wrapRequest(std::bind(&LogService::handleStatus, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_ADMIN));
    _server->on(LOG_FILE_PATH, HTTP_GET,
                _securityManager->wrapRequest(std::bind(&LogService::handleFile, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_AUTHENTICATED));
    _server->on(LOG_FILE_PATH, HTTP_DELETE,
                _securityManager->wrapRequest(std::bind(&LogService::handleFileDelete, this, std::placeholders::_1),
                                              AuthenticationPredicates::IS_ADMIN));
    // Two events: what a guest may read is decided line by line, and an event goes to all its subscribers alike
    _socket->registerEvent(LOG_EVENT, AuthenticationPredicates::IS_ADMIN);
    _socket->registerEvent(LOG_EVENT_GUEST);
    _socket->registerEvent(LOG_EVENT_STATUS, AuthenticationPredicates::IS_ADMIN);
}

void LogService::applySettings()
{
    LogBuffer::setLevel((esp_log_level_t)_state.level);
    _serialLevel = _state.serialLevel;
    _fileLevel = _state.fileLevel;
    _syslogLevel = _state.syslogLevel;
    _guestLevel = _state.guestLevel;
    _syslogChanged = true;
}

void LogService::_taskEntry(void *self)
{
    static_cast<LogService *>(self)->_task();
}

void LogService::_task()
{
    // What the libraries log while this task sends a line somewhere would be the next line to send
    LogBuffer::limitTask(xTaskGetCurrentTaskHandle(), ESP_LOG_INFO);

    _serialCursor = LogBuffer::start();
    _fileCursor = LogBuffer::start();
    _syslogCursor = LogBuffer::start();
    LogBuffer::Cursor cursor = LogBuffer::start();
    replayPreviousRun();
    uint32_t sinceStatus = 0;

    for (;;)
    {
        vTaskDelay(pdMS_TO_TICKS(LOG_TASK_PERIOD_MS));

        serialPass();
        filePass();
        countPass();
        syslogPass();

        if (++sinceStatus >= LOG_STATUS_EVENT_MS / LOG_TASK_PERIOD_MS)
        {
            sinceStatus = 0;
            if (_socket->hasSubscribers(LOG_EVENT_STATUS))
            {
                JsonDocument status;
                JsonObject root = status.to<JsonObject>();
                statusInto(root);
                _socket->emitEvent(LOG_EVENT_STATUS, root);
            }
        }

        const uint8_t guestLevel = _guestLevel;
        const bool toAdmins = _socket->hasSubscribers(LOG_EVENT);
        const bool toGuests = guestLevel > 0 && _socket->hasSubscribers(LOG_EVENT_GUEST);
        if (!toAdmins && !toGuests)
        { // nobody to carry lines to: only what comes from now on, once there is
            cursor = LogBuffer::end();
            _wasToAdmins = _wasToGuests = false;
            continue;
        }

        // An event tells which lines it covers - all after `prev` up to `last` -, so that a page
        // sees when it missed some (it subscribed later, or lost the connection) and fetches them.
        const uint32_t before = cursor.seq - 1;
        if (!toAdmins || !_wasToAdmins)
            _adminsCovered = before;
        if (!toGuests || !_wasToGuests)
            _guestsCovered = before;
        _wasToAdmins = toAdmins;
        _wasToGuests = toGuests;

        JsonDocument forAdmins, forGuests;
        int adminLines = 0, guestLines = 0;
        uint32_t scanned = before;
        auto send = [&](const char *event, JsonDocument &document, int &lines, uint32_t &covered)
        {
            if (lines > 0)
            {
                document["prev"] = covered;
                document["last"] = scanned;
                document["now"] = nowMs();
                JsonObject root = document.as<JsonObject>();
                _socket->emitEvent(event, root);
                _eventLines += lines;
                document.clear();
                lines = 0;
            }
            covered = scanned; // also without an event: there was nothing for its readers up to here
        };
        auto add = [&](JsonDocument &document, int &lines)
        {
            JsonArray entry = document["lines"].add<JsonArray>();
            entry.add(_line.seq);
            entry.add(_line.ms);
            entry.add((int)_line.level);
            entry.add(String(_line.text)); // a copy: _line is used again
            lines++;
        };

        uint32_t skipped = 0;
        for (int n = 0; n < LOG_LINES_PER_PASS && LogBuffer::read(cursor, _line, &skipped); n++)
        {
            scanned = _line.seq;
            makePrintable(_line.text);
            if (toAdmins)
            {
                add(forAdmins, adminLines);
                if (adminLines >= LOG_LINES_PER_EVENT)
                    send(LOG_EVENT, forAdmins, adminLines, _adminsCovered);
            }
            if (toGuests && _line.level <= guestLevel)
            {
                add(forGuests, guestLines);
                if (guestLines >= LOG_LINES_PER_EVENT)
                    send(LOG_EVENT_GUEST, forGuests, guestLines, _guestsCovered);
            }
        }
        if (toAdmins)
            send(LOG_EVENT, forAdmins, adminLines, _adminsCovered);
        if (toGuests)
            send(LOG_EVENT_GUEST, forGuests, guestLines, _guestsCovered);
    }
}

void LogService::filePass()
{
    const uint8_t setLevel = _fileLevel;
    if (_fileCountAnew.exchange(false))
    {
        _fileDropped = _fileMissing = 0;
        if (setLevel == 0 || _fileUntil != 0)
        { // deleted after a switch-off: what still waited is not written into a new file
            _fileOnLevel = 0;
            _fileUntil = 0;
            _fileCursor = LogBuffer::end();
        }
    }
    if (setLevel != 0)
    {
        _fileOnLevel = setLevel;
        _fileUntil = 0;
    }
    else if (_fileOnLevel != 0 && _fileUntil == 0)
    { // switched off: the lines logged up to here are still written, with the level of before
        _fileUntil = LogBuffer::newest();
        if (_fileUntil == 0)
            _fileOnLevel = 0;
    }
    const uint8_t fileLevel = _fileOnLevel;
    if (fileLevel == 0 || _block == nullptr)
    { // only what comes from now on, once the files are switched on
        _fileOnLevel = 0;
        _fileUntil = 0;
        _fileCursor = LogBuffer::end();
        return;
    }
    const uint32_t until = setLevel != 0 ? UINT32_MAX : _fileUntil;
    // The lines wait in the ring until the block has room for them: the writer task takes the block
    // when it gets to it, which is not at once while it writes something else. A line is left out
    // only when the ring is about to give it up and the block still has no room - or when the ring
    // gave it up before this task got to it. Both are counted, and the file says where lines are
    // missing. Lines above the level of the files are stepped over inside the ring.
    auto blockIsFull = [this]()
    {
        Take block(_blockMutex);
        return LOG_FILE_BLOCK_BYTES - _blockUsed < 2 * (LOG_LINE_MAX + 40); // a line of any length, its time, and a note
    };
    auto noteMissing = [this](uint32_t ms)
    {
        LogBuffer::Line &note = _noteLine;
        note.level = ESP_LOG_WARN;
        note.ms = ms;
        note.length = snprintf(note.text, sizeof(note.text), "%s: %lu lines are missing here - they came faster than they could be written",
                               TAG, (unsigned long)_fileMissing);
        _fileMissing = 0;
        toFile(note);
    };
    uint32_t missed = 0;
    bool full = false;
    bool nothingWaits = false; // every line for the files was taken
    for (int n = 0; n < LOG_LINES_PER_PASS; n++)
    {
        full = blockIsFull();
        if (full && !LogBuffer::closeToLoss(_fileCursor))
            break;
        if (!LogBuffer::read(_fileCursor, _line, &missed, fileLevel))
        {
            nothingWaits = true;
            break;
        }
        _fileDropped += missed;
        _fileMissing += missed;
        missed = 0;
        if (_line.seq > until)
        { // logged after the files were switched off
            nothingWaits = true;
            break;
        }
        if (full && !LogBuffer::closeToLoss(_fileCursor))
        { // what was close to being lost were lines above the level of the files: this one can wait
            LogBuffer::unread(_fileCursor, _line);
            break;
        }
        if (full)
        {
            _fileDropped++;
            _fileMissing++;
            continue;
        }
        if (_fileMissing > 0)
            noteMissing(_line.ms);
        makePrintable(_line.text);
        toFile(_line);
    }
    _fileDropped += missed;
    _fileMissing += missed;
    if (nothingWaits)
    {
        // Lines left out at the end are told now: the next line may be long in coming
        if (_fileMissing > 0 && !(full = blockIsFull()))
            noteMissing(nowMs());
        if (setLevel == 0 && _fileMissing == 0)
        { // all written that was logged before the files were switched off
            _fileOnLevel = 0;
            _fileUntil = 0;
            _fileCursor = LogBuffer::end();
        }
    }
    if (_blockTouched || full)
    {
        _blockTouched = false;
        DeferredWriter::markDirty(this, full || _blockUsed > LOG_FILE_BLOCK_BYTES / 2);
    }
}

void LogService::replayPreviousRun()
{
    const esp_reset_reason_t reason = esp_reset_reason();
    const bool asked = reason == ESP_RST_POWERON || reason == ESP_RST_SW || reason == ESP_RST_DEEPSLEEP || reason == ESP_RST_EXT ||
                       reason == ESP_RST_USB || reason == ESP_RST_JTAG || reason == ESP_RST_SDIO;
    size_t position = 0;
    if (!asked && LogBuffer::previousRun(position, _line))
    {
        char text[LOG_LINE_MAX];
        snprintf(text, sizeof(text), "%s: The device restarted without being asked to (%s). The last lines logged before:", TAG,
                 resetReasonName(reason));
        LogBuffer::add(ESP_LOG_WARN, text);
        position = 0;
        while (LogBuffer::previousRun(position, _line))
        {
            snprintf(text, sizeof(text), "%s: | %c (%lu) %s", TAG, letterOf(_line.level), (unsigned long)_line.ms, _line.text);
            LogBuffer::add(ESP_LOG_WARN, text);
        }
    }
    LogBuffer::dropPreviousRun();
}

// ---------------------------------------------------------------------------------------------
// Serial port
// ---------------------------------------------------------------------------------------------

void LogService::serialPass()
{
    const uint8_t level = _serialLevel;
    if (level == 0)
    {
        _serialCursor = LogBuffer::end();
        _serialOutLength = _serialOutSent = 0;
        _serialSkipped = 0;
        return;
    }
    for (int n = 0; n < LOG_LINES_PER_PASS; n++)
    {
        if (_serialOutSent >= _serialOutLength)
        { // the next line
            if (!LogBuffer::read(_serialCursor, _line, &_serialSkipped, level))
                return;
            _serialOutSent = 0;
            _serialOutLength = 0;
            if (_serialSkipped > 0)
            {
                _serialOutLength = snprintf(_serialOut, sizeof(_serialOut), "W (%lu) %s: %lu lines were not printed - the serial port did not take them in time\n",
                                            (unsigned long)_line.ms, TAG, (unsigned long)_serialSkipped);
                _serialSkippedTotal += _serialSkipped;
                _serialSkipped = 0;
            }
            _serialOutLength += snprintf(_serialOut + _serialOutLength, sizeof(_serialOut) - _serialOutLength, "%c (%lu) %s\n",
                                         letterOf(_line.level), (unsigned long)_line.ms, _line.text);
            if (_serialOutLength >= sizeof(_serialOut))
                _serialOutLength = sizeof(_serialOut) - 1;
        }
        // Only what the port takes at once - a port nobody reads from takes nothing, and nothing waits for it
        const int room = Serial.availableForWrite();
        if (room <= 0)
            return;
        const size_t part = std::min((size_t)room, _serialOutLength - _serialOutSent);
        _serialOutSent += Serial.write((const uint8_t *)_serialOut + _serialOutSent, part);
        if (_serialOutSent < _serialOutLength)
            return;
    }
}

// ---------------------------------------------------------------------------------------------
// Files
// ---------------------------------------------------------------------------------------------

String LogService::fileName(uint32_t number)
{
    char name[40];
    snprintf(name, sizeof(name), LOG_FILE_DIR "/log-%06lu.txt", (unsigned long)number);
    return String(name);
}

void LogService::scanFiles()
{
    Take files(_filesMutex);
    _firstFile = 1;
    _lastFile = 0;
    _lastFileBytes = 0;
    _filesBytes = 0;
    if (!_fs->exists(LOG_FILE_DIR))
    {
        _fs->mkdir(LOG_FILE_DIR);
        return;
    }
    File directory = _fs->open(LOG_FILE_DIR);
    if (!directory || !directory.isDirectory())
        return;
    bool any = false;
    for (File file = directory.openNextFile(); file; file = directory.openNextFile())
    {
        unsigned long number = 0;
        if (sscanf(file.name(), "log-%lu.txt", &number) != 1 || number == 0)
            continue;
        const size_t size = file.size();
        if (!any || number < _firstFile)
            _firstFile = number;
        if (!any || number > _lastFile)
        {
            _lastFile = number;
            _lastFileBytes = size;
        }
        _filesBytes += size;
        any = true;
    }
    if (any)
    {
        _countFile = _firstFile;
        _countUntilFile = _lastFile;
        _countOffset = 0;
        memset(_countBefore, '\n', sizeof(_countBefore));
        _countLastBytes = _lastFileBytes;
        _filesRotating = _lastFile - _firstFile + 1 >= LOG_FILE_TOTAL_BYTES / LOG_FILE_BYTES;
    }
}

// A line begins with the letter of its level: "E (2026-12-11 10:31:48.123) text". `before` holds
// the three characters ahead of `text` and is moved on to its end.
void LogService::countLines(LineCounts &counts, const char *text, size_t length, char before[3])
{
    char third = before[0], second = before[1], last = before[2];
    for (size_t at = 0; at < length; at++)
    {
        const char now = text[at];
        if (now == '\n')
            counts.lines++;
        else if (now == '(' && last == ' ' && third == '\n')
        {
            counts.errors += second == 'E';
            counts.warnings += second == 'W';
        }
        third = second;
        second = last;
        last = now;
    }
    before[0] = third;
    before[1] = second;
    before[2] = last;
}

void LogService::countPass()
{
    Take files(_filesMutex);

    // The time of the oldest line: the first line of the oldest file
    if (_lastFile < _firstFile)
    {
        _filesSince[0] = 0;
        _sinceFile = 0;
    }
    else if (_sinceFile != _firstFile)
    {
        char head[40] = "";
        File file = _fs->open(fileName(_firstFile), FILE_READ);
        const size_t length = file ? file.read((uint8_t *)head, sizeof(head) - 1) : 0;
        file.close();
        head[length] = 0;
        _filesSince[0] = 0;
        const char *end = strchr(head, ')'); // "I (2026-12-11 10:31:48.123) text"
        if (length > 3 && head[1] == ' ' && head[2] == '(' && end != nullptr && (size_t)(end - head - 3) < sizeof(_filesSince))
        {
            memcpy(_filesSince, head + 3, end - head - 3);
            _filesSince[end - head - 3] = 0;
        }
        _sinceFile = _firstFile;
    }

    // The lines of the files a start found, one piece per pass
    if (_countFile < _firstFile)
    { // removed meanwhile
        _countFile = _firstFile;
        _countOffset = 0;
        memset(_countBefore, '\n', sizeof(_countBefore));
    }
    if (_countFile > _countUntilFile)
    {
        if (_countBuffer != nullptr)
        {
            heap_caps_free(_countBuffer);
            _countBuffer = nullptr;
        }
        return;
    }
    if (_countBuffer == nullptr)
        _countBuffer = (char *)heap_caps_malloc_prefer(LOG_FILE_COUNT_BYTES, 2, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT, MALLOC_CAP_8BIT);
    if (_countBuffer == nullptr)
        return;
    size_t most = LOG_FILE_COUNT_BYTES;
    if (_countFile == _countUntilFile)
        most = std::min(most, _countLastBytes > _countOffset ? _countLastBytes - _countOffset : 0);
    size_t length = 0;
    if (most > 0)
    {
        File file = _fs->open(fileName(_countFile), FILE_READ);
        if (file && file.seek(_countOffset))
            length = file.read((uint8_t *)_countBuffer, most);
        file.close();
    }
    LineCounts found;
    countLines(found, _countBuffer, length, _countBefore);
    LineCounts &ofFile = _fileLineCounts[_countFile % FILE_SLOTS];
    ofFile.lines += found.lines;
    ofFile.errors += found.errors;
    ofFile.warnings += found.warnings;
    _filesLines.lines += found.lines;
    _filesLines.errors += found.errors;
    _filesLines.warnings += found.warnings;
    _countOffset += length;
    if (length < LOG_FILE_COUNT_BYTES)
    { // the end of this file
        _countFile++;
        _countOffset = 0;
        memset(_countBefore, '\n', sizeof(_countBefore));
    }
}

void LogService::toFile(const LogBuffer::Line &line)
{
    if (_block == nullptr)
        return;
    char stamp[32];
    localStamp(line.ms, stamp, sizeof(stamp));
    Take block(_blockMutex);
    if (_fileLevel == 0 && _fileCountAnew)
        return; // switched off and deleted meanwhile: nothing more for a new file
    const size_t room = LOG_FILE_BLOCK_BYTES - _blockUsed;
    const size_t needed = 6 + strlen(stamp) + line.length; // "I (" + ") " + line end
    if (needed > room)
    { // the writer task did not get to it in time (a long write of something else): the line is not in the file
        _fileDropped++;
        return;
    }
    _blockUsed += snprintf(_block + _blockUsed, room, "%c (%s) %s\n", letterOf(line.level), stamp, line.text);
    _blockTouched = true;
}

bool LogService::writeDeferred(const char *why)
{
    // What the file system and the flash driver log about this write would be the next thing to write
    LogBuffer::Quiet quiet;
    Take files(_filesMutex);
    size_t length;
    {
        Take block(_blockMutex);
        std::swap(_block, _writing);
        length = _blockUsed;
        _blockUsed = 0;
    }
    if (length == 0 || _writing == nullptr)
        return true;

    if (_lastFile < _firstFile || _lastFileBytes >= LOG_FILE_BYTES)
    { // a new file - and the oldest ones go until there is room for it
        _lastFile++;
        _lastFileBytes = 0;
        _fileLineCounts[_lastFile % FILE_SLOTS] = LineCounts();
        const uint32_t most = LOG_FILE_TOTAL_BYTES / LOG_FILE_BYTES;
        while (_firstFile < _lastFile &&
               (_lastFile - _firstFile + 1 > most || ESPFS.totalBytes() - ESPFS.usedBytes() < LOG_FILE_KEEP_FREE_BYTES))
        {
            const String oldest = fileName(_firstFile);
            File file = _fs->open(oldest, FILE_READ);
            const size_t size = file ? file.size() : 0;
            file.close();
            _fs->remove(oldest);
            _filesBytes -= std::min(size, _filesBytes);
            LineCounts &gone = _fileLineCounts[_firstFile % FILE_SLOTS];
            _filesLines.lines -= std::min(gone.lines, _filesLines.lines);
            _filesLines.errors -= std::min(gone.errors, _filesLines.errors);
            _filesLines.warnings -= std::min(gone.warnings, _filesLines.warnings);
            gone = LineCounts();
            _filesRotating = true;
            _firstFile++;
        }
    }
    File file = _fs->open(fileName(_lastFile), FILE_APPEND);
    const size_t written = file ? file.write((const uint8_t *)_writing, length) : 0;
    file.close();
    _lastFileBytes += written;
    _filesBytes += written;
    _fileWrites++;
    LineCounts added;
    countLines(added, _writing, written, _writtenBefore);
    LineCounts &ofFile = _fileLineCounts[_lastFile % FILE_SLOTS];
    ofFile.lines += added.lines;
    ofFile.errors += added.errors;
    ofFile.warnings += added.warnings;
    _filesLines.lines += added.lines;
    _filesLines.errors += added.errors;
    _filesLines.warnings += added.warnings;
    if (written != length)
    {
        _fileDropped++;
        return false;
    }
    return true;
}

void LogService::removeFilesLocked()
{
    for (uint32_t number = _firstFile; number <= _lastFile && _lastFile >= _firstFile; number++)
        _fs->remove(fileName(number));
    _firstFile = _lastFile + 1; // numbers go on: a download in progress does not start again
    _lastFileBytes = 0;
    _filesBytes = 0;
    for (LineCounts &ofFile : _fileLineCounts)
        ofFile = LineCounts();
    _filesLines = LineCounts();
    _countFile = 1; // nothing left to count
    _countUntilFile = 0;
    _filesRotating = false;
    _filesSince[0] = 0;
    _sinceFile = 0;
}

// ---------------------------------------------------------------------------------------------
// Syslog
// ---------------------------------------------------------------------------------------------

void LogService::syslogPass()
{
    if (_syslogChanged.exchange(false))
    {
        read([&](LogSettings &settings)
             {
                 _syslogHostNow = settings.syslogHost;
                 _syslogPortNow = settings.syslogPort; });
        IPAddress address;
        _syslogIsName = !address.fromString(_syslogHostNow);
        _syslogAddress = 0;
        _syslogLookupAt = 0;
        _syslogStarted = false;
    }
    const uint8_t level = _syslogLevel;
    if (level == 0 || _syslogHostNow.isEmpty())
    {
        if (_syslogSocket >= 0)
        {
            closesocket(_syslogSocket);
            _syslogSocket = -1;
        }
        _syslogCursor = LogBuffer::end(); // switched on later: what is logged from then on
        _syslogMissing = 0;
        _syslogStarted = false;
        return;
    }
    const uint32_t now = millis();
    const bool due = _syslogLookupAt == 0 ||
                     now - _syslogLookupAt > (_syslogAddress == 0 ? LOG_SYSLOG_RETRY_MS : LOG_SYSLOG_REFRESH_MS);
    if (due && WiFi.isConnected() && (_syslogAddress == 0 || _syslogIsName))
    {
        _syslogLookupAt = now | 1;
        IPAddress address;
        if (address.fromString(_syslogHostNow) || WiFi.hostByName(_syslogHostNow.c_str(), address) == 1)
            _syslogAddress = (uint32_t)address;
        _syslogName = WiFi.getHostname();
        if (_syslogName.isEmpty())
            _syslogName = "-";
    }
    if (_syslogSocket < 0)
        _syslogSocket = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (_syslogSocket < 0 || _syslogAddress == 0)
    {
        // No network yet, or the server is not found: the lines wait in the buffer - the lines of the start
        // above all, and those of the run before it that a crash ended. What the buffer gives up meanwhile
        // is counted when the reading gets there.
        _syslogStarted = false;
        return;
    }
    if (_syslogPauseUntil != 0)
    {
        if ((int32_t)(now - _syslogPauseUntil) < 0)
            return;
        _syslogPauseUntil = 0;
    }
    // The first datagram to a server makes the network ask for its hardware address, and it keeps only a few
    // datagrams until the answer is there: the lines that waited follow after a moment
    auto firstOfServer = [this, now]()
    {
        if (_syslogStarted)
            return false;
        _syslogStarted = true;
        _syslogPauseUntil = (now + LOG_SYSLOG_FIRST_MS) | 1;
        return true;
    };
    for (int n = 0; n < LOG_SYSLOG_LINES_PER_PASS; n++)
    {
        uint32_t skipped = 0;
        const bool more = LogBuffer::read(_syslogCursor, _line, &skipped, level);
        _syslogDropped += skipped;
        _syslogMissing += skipped;
        if (_syslogMissing > 0)
        { // the server is told where lines are missing, as the files and the serial port are
            LogBuffer::Line &note = _noteLine;
            note.level = ESP_LOG_WARN;
            note.ms = more ? _line.ms : nowMs();
            note.length = snprintf(note.text, sizeof(note.text), "%s: %lu lines are missing here - they could not be sent",
                                   TAG, (unsigned long)_syslogMissing);
            const SyslogResult told = toSyslog(note);
            if (told == SyslogResult::Sent)
                _syslogMissing = 0;
            if (told == SyslogResult::Later || (told == SyslogResult::Sent && firstOfServer()))
            { // the line that follows the note is taken again at the next pass
                if (more)
                    LogBuffer::unread(_syslogCursor, _line);
                return;
            }
        }
        if (!more)
            return;
        makePrintable(_line.text);
        const SyslogResult result = toSyslog(_line);
        if (result == SyslogResult::Later)
        { // the task does not wait for the network: the line is taken again at the next pass
            LogBuffer::unread(_syslogCursor, _line);
            return;
        }
        if (result == SyslogResult::Sent)
            _syslogSent++;
        else
        {
            _syslogDropped++;
            _syslogMissing++;
        }
        if (firstOfServer())
            return;
    }
}

LogService::SyslogResult LogService::toSyslog(const LogBuffer::Line &line)
{
    // RFC 5424: <priority>1 time host application process message-id structured-data message
    static const uint8_t SEVERITY[] = {6, 3, 4, 6, 7, 7}; // error, warning, informational, debug, debug
    const int priority = 16 * 8 + SEVERITY[line.level <= ESP_LOG_VERBOSE ? line.level : ESP_LOG_INFO]; // facility local0
    char stamp[40] = "-";
    const int64_t wall = wallClockMs(line.ms);
    if (wall != 0)
    {
        const time_t seconds = wall / 1000;
        struct tm parts;
        gmtime_r(&seconds, &parts);
        const size_t length = strftime(stamp, sizeof(stamp), "%Y-%m-%dT%H:%M:%S", &parts);
        snprintf(stamp + length, sizeof(stamp) - length, ".%03dZ", (int)(wall % 1000));
    }
    char packet[LOG_LINE_MAX + 160];
    int length = snprintf(packet, sizeof(packet), "<%d>1 %s %s %s - - - %s", priority, stamp, _syslogName.c_str(), APP_NAME, line.text);
    if (length >= (int)sizeof(packet))
        length = sizeof(packet) - 1;

    struct sockaddr_in to = {};
    to.sin_family = AF_INET;
    to.sin_port = htons(_syslogPortNow);
    to.sin_addr.s_addr = _syslogAddress;
    // Never waits for the network
    if (sendto(_syslogSocket, packet, length, MSG_DONTWAIT, (struct sockaddr *)&to, sizeof(to)) == length)
        return SyslogResult::Sent;
    switch (errno)
    {
    case ENOMEM: // no room in the buffers of the network right now
    case ENOBUFS:
    case EAGAIN:
#if EWOULDBLOCK != EAGAIN
    case EWOULDBLOCK:
#endif
    case ENETDOWN: // the network is away
    case ENETUNREACH:
    case EHOSTUNREACH:
        return SyslogResult::Later;
    default:
        return SyslogResult::Failed;
    }
}

// ---------------------------------------------------------------------------------------------
// HTTP
// ---------------------------------------------------------------------------------------------

int LogService::allowedLevel(PsychicRequest *request)
{
    Authentication authentication = _securityManager->authenticateRequest(request);
    if (AuthenticationPredicates::IS_ADMIN(authentication))
        return LOG_BUILD_MAX_LEVEL;
    return _guestLevel;
}

esp_err_t LogService::handleRead(PsychicRequest *request)
{
    LogBuffer::Quiet quiet; // not the server's lines about sending the log
    const int allowed = allowedLevel(request);
    uint32_t after = 0;
    if (request->hasParam("after"))
        after = strtoul(request->getParam("after")->value().c_str(), nullptr, 10);
    if (after > LogBuffer::newest())
        after = 0; // a number from before a restart: the lines are counted from 1 again

    PsychicJsonResponse response = PsychicJsonResponse(request, false);
    JsonObject root = response.getRoot();
    root["level"] = (int)LogBuffer::level();
    root["allowed"] = allowed;
    root["now"] = nowMs();
    JsonArray lines = root["lines"].to<JsonArray>();

    std::unique_ptr<LogBuffer::Line> line(new LogBuffer::Line);
    LogBuffer::Cursor cursor = LogBuffer::from(after + 1);
    uint32_t skipped = 0;
    size_t bytes = 0;
    bool more = false;
    for (int n = 0; allowed > 0; )
    {
        if (n >= LOG_READ_LINES || bytes >= LOG_READ_BYTES)
        {
            more = cursor.seq <= LogBuffer::newest();
            break;
        }
        if (!LogBuffer::read(cursor, *line, &skipped))
            break;
        if (line->level > allowed)
            continue;
        makePrintable(line->text);
        JsonArray entry = lines.add<JsonArray>();
        entry.add(line->seq);
        entry.add(line->ms);
        entry.add((int)line->level);
        entry.add(String(line->text));
        bytes += line->length + 24;
        n++;
    }
    root["next"] = cursor.seq - 1; // the `after` of the next request
    root["more"] = more;
    return response.send();
}

esp_err_t LogService::handleStatus(PsychicRequest *request)
{
    PsychicJsonResponse response = PsychicJsonResponse(request, false);
    statusInto(response.getRoot());
    return response.send();
}

void LogService::statusInto(JsonObject root)
{
    const LogBuffer::Counters counters = LogBuffer::counters();
    root["active"] = LogBuffer::active();
    root["level"] = (int)LogBuffer::level();
    root["newest"] = LogBuffer::newest();
    JsonArray lines = root["lines"].to<JsonArray>();
    for (int level = ESP_LOG_ERROR; level <= ESP_LOG_VERBOSE; level++)
        lines.add(counters.lines[level]);
    root["overwritten"] = counters.overwritten;
    root["cut"] = counters.cut;
    root["from_isr"] = counters.fromIsr;
    root["limited"] = counters.limited;

    JsonObject serial = root["serial"].to<JsonObject>();
    serial["skipped"] = _serialSkippedTotal;

    JsonObject file = root["file"].to<JsonObject>();
    {
        Take files(_filesMutex);
        file["files"] = _lastFile >= _firstFile ? _lastFile - _firstFile + 1 : 0;
        file["bytes"] = _filesBytes;
        file["max_bytes"] = LOG_FILE_TOTAL_BYTES;
        file["writes"] = _fileWrites;
        file["dropped"] = _fileDropped;
        if (_countFile > _countUntilFile)
        { // not while the files a start found are still being counted
            file["lines"] = _filesLines.lines;
            file["errors"] = _filesLines.errors;
            file["warnings"] = _filesLines.warnings;
        }
        file["since"] = _filesSince;
        file["rotating"] = _filesRotating;
    }

    JsonObject syslog = root["syslog"].to<JsonObject>();
    syslog["address"] = _syslogAddress != 0 ? IPAddress(_syslogAddress).toString() : String("");
    syslog["sent"] = _syslogSent.load();
    syslog["dropped"] = _syslogDropped.load();

    root["event_lines"] = _eventLines;
}

esp_err_t LogService::handleFile(PsychicRequest *request)
{
    LogBuffer::Quiet quiet;
    LevelFilter filter;
    filter.allowed = allowedLevel(request);
    if (filter.allowed == 0)
        return request->reply(403);
    char *buffer = (char *)heap_caps_malloc_prefer(LOG_FILE_BLOCK_BYTES, 2, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT, MALLOC_CAP_8BIT);
    if (buffer == nullptr)
        return request->reply(503);

    httpd_resp_set_status(request->request(), "200 OK");
    PsychicResponse response(request);
    response.setCode(200);
    response.setContentType("text/plain; charset=utf-8");
    response.addHeader("Content-Disposition", "attachment; filename=\"log.txt\"");
    response.sendHeaders();

    // File after file, piece by piece, and the lock only while a piece is read: the writer task
    // is not kept waiting for a slow download. A file that is removed meanwhile is left out.
    esp_err_t result = ESP_OK;
    uint32_t number = 0;
    size_t offset = 0;
    bool done = false;
    while (!done && result == ESP_OK)
    {
        size_t length = 0;
        {
            Take files(_filesMutex);
            if (number < _firstFile)
            {
                number = _firstFile;
                offset = 0;
            }
            if (number <= _lastFile && _lastFile >= _firstFile)
            {
                File file = _fs->open(fileName(number), FILE_READ);
                if (file && file.seek(offset))
                    length = file.read((uint8_t *)buffer, LOG_FILE_BLOCK_BYTES);
                file.close();
                if (length < LOG_FILE_BLOCK_BYTES)
                {
                    number++;
                    offset = 0;
                }
                else
                {
                    offset += length;
                }
            }
            else
            { // and what is not written yet
                Take block(_blockMutex);
                length = _blockUsed;
                if (_block != nullptr)
                    memcpy(buffer, _block, length);
                else
                    length = 0;
                done = true;
            }
        }
        length = filter.apply(buffer, length);
        if (length > 0)
            result = response.sendChunk((uint8_t *)buffer, length);
    }
    heap_caps_free(buffer);
    if (result != ESP_OK)
        return result;
    return response.finishChunking();
}

esp_err_t LogService::handleFileDelete(PsychicRequest *request)
{
    {
        LogBuffer::Quiet quiet;
        Take files(_filesMutex);
        Take block(_blockMutex);
        removeFilesLocked();
        _blockUsed = 0;
        _fileCountAnew = true; // inside the lock: no line of before gets into the block after this
    }
    ESP_LOGI(TAG, "Log files deleted");
    return request->reply(200);
}
