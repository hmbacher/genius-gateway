#ifndef LogService_h
#define LogService_h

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

#include <atomic>
#include <DeferredWriter.h>
#include <EventSocket.h>
#include <FSPersistence.h>
#include <HttpEndpoint.h>
#include <LogBuffer.h>
#include <SecurityManager.h>

#ifndef FACTORY_LOG_LEVEL
#define FACTORY_LOG_LEVEL 3 // info
#endif
#ifndef FACTORY_LOG_SERIAL_LEVEL
#define FACTORY_LOG_SERIAL_LEVEL 3
#endif
#ifndef FACTORY_LOG_FILE_LEVEL
#define FACTORY_LOG_FILE_LEVEL 0 // off
#endif
#ifndef FACTORY_LOG_SYSLOG_LEVEL
#define FACTORY_LOG_SYSLOG_LEVEL 0
#endif
#ifndef FACTORY_LOG_SYSLOG_HOST
#define FACTORY_LOG_SYSLOG_HOST ""
#endif
#ifndef FACTORY_LOG_SYSLOG_PORT
#define FACTORY_LOG_SYSLOG_PORT 514
#endif
#ifndef FACTORY_LOG_GUEST_LEVEL
#define FACTORY_LOG_GUEST_LEVEL 3
#endif

/// Flash the log files may take in all, and the size of one of them
#ifndef LOG_FILE_TOTAL_BYTES
#define LOG_FILE_TOTAL_BYTES (512 * 1024)
#endif
#ifndef LOG_FILE_BYTES
#define LOG_FILE_BYTES (64 * 1024)
#endif
/// Lines wait in RAM until this much is collected or LOG_FILE_MAX_DELAY_MS passed, and are written in one piece
#ifndef LOG_FILE_BLOCK_BYTES
#define LOG_FILE_BLOCK_BYTES 8192
#endif
#ifndef LOG_FILE_MAX_DELAY_MS
#define LOG_FILE_MAX_DELAY_MS 10000
#endif
/// The file system keeps this much free of log files
#ifndef LOG_FILE_KEEP_FREE_BYTES
#define LOG_FILE_KEEP_FREE_BYTES (192 * 1024)
#endif

/// How often the task looks for new lines
#ifndef LOG_TASK_PERIOD_MS
#define LOG_TASK_PERIOD_MS 100
#endif

#define LOG_SETTINGS_FILE "/config/logSettings.json"
#define LOG_SETTINGS_PATH "/rest/logSettings"
#define LOG_READ_PATH "/rest/log"
#define LOG_STATUS_PATH "/rest/log/status"
#define LOG_FILE_PATH "/rest/log/file"
#define LOG_FILE_DIR "/log"

#define LOG_EVENT "log"             ///< New lines, for administrators
#define LOG_EVENT_GUEST "log-guest" ///< New lines up to the guest level, for every signed-in user
#define LOG_EVENT_STATUS "log-status" ///< What GET /rest/log/status answers, for administrators, every LOG_STATUS_EVENT_MS

/// The Log page shows the state of the outputs. As an event: a request over HTTP every few seconds
/// would fill the log it shows at debug level - the HTTP server logs about 80 lines per request.
#define LOG_STATUS_EVENT_MS 3000

/**
 * Levels are numbers everywhere: 0 off, 1 error, 2 warning, 3 info, 4 debug, 5 verbose
 * (esp_log_level_t).
 */
class LogSettings
{
public:
    uint8_t level = FACTORY_LOG_LEVEL;              ///< What the firmware logs at all (1-5)
    uint8_t serialLevel = FACTORY_LOG_SERIAL_LEVEL; ///< Of that, what goes to the serial port (0-5)
    uint8_t fileLevel = FACTORY_LOG_FILE_LEVEL;     ///< ... to the files (0-5)
    uint8_t syslogLevel = FACTORY_LOG_SYSLOG_LEVEL; ///< ... to the syslog server (0-5)
    String syslogHost = FACTORY_LOG_SYSLOG_HOST;
    uint16_t syslogPort = FACTORY_LOG_SYSLOG_PORT;
    uint8_t guestLevel = FACTORY_LOG_GUEST_LEVEL; ///< ... users without administrator rights may read (0-5)

    static void read(LogSettings &settings, JsonObject &root);
    static StateUpdateResult update(JsonObject &root, LogSettings &settings, const String &originId);
};

/**
 * Carries the lines of the LogBuffer to where they are read: the serial port, files, a syslog
 * server and the web interface - each with a level of its own, all of them from one task of the
 * lowest priority. Nothing here is in the way of the task that logs.
 *
 * - Serial port: only what the port takes without waiting. With no reader it takes nothing, and
 *   a reader that connects gets what the buffer still holds.
 * - Files: a ring of LOG_FILE_TOTAL_BYTES in LOG_FILE_DIR, written block by block by the
 *   DeferredWriter task. Off by default.
 * - Syslog: one UDP datagram per line (RFC 5424). Off by default. While the network is away or the
 *   server is not found, the lines wait in the buffer - those of the start reach the server too.
 * - Web interface: GET /rest/log for what the buffer holds, the events "log" and "log-guest"
 *   for what is new.
 *
 * After a restart that was not asked for, the last lines of the run before are logged again -
 * they are the ones that never got anywhere.
 */
class LogService : public StatefulService<LogSettings>, public DeferredWritable
{
public:
    LogService(PsychicHttpServer *server, FS *fs, SecurityManager *securityManager, EventSocket *socket);

    /// Load the settings, apply the level, start the task. As early as the file system allows.
    void begin();

    /// Register the HTTP endpoints and the events. Before the server starts.
    void beginEndpoints();

    bool writeDeferred(const char *why) override;

private:
    PsychicHttpServer *_server;
    FS *_fs;
    SecurityManager *_securityManager;
    EventSocket *_socket;
    HttpEndpoint<LogSettings> _httpEndpoint;
    FSPersistence<LogSettings> _fsPersistence;

    // What the task needs of the settings, readable without the lock of the service
    std::atomic<uint8_t> _serialLevel{FACTORY_LOG_SERIAL_LEVEL};
    std::atomic<uint8_t> _fileLevel{FACTORY_LOG_FILE_LEVEL};
    std::atomic<uint8_t> _syslogLevel{FACTORY_LOG_SYSLOG_LEVEL};
    std::atomic<uint8_t> _guestLevel{FACTORY_LOG_GUEST_LEVEL};
    std::atomic<bool> _syslogChanged{true};

    TaskHandle_t _taskHandle = nullptr;
    LogBuffer::Line _line; ///< The task's
    LogBuffer::Line _noteLine; ///< ... and one for what the task itself has to say in a file or to the syslog server

    // Serial port
    LogBuffer::Cursor _serialCursor;
    LogBuffer::Cursor _fileCursor{}; ///< The files read at their own pace: they wait for the writer task
    uint32_t _serialSkipped = 0;      ///< Lines the buffer gave up before the port took them, not reported yet
    uint32_t _serialSkippedTotal = 0; ///< ... and all of them
    char _serialOut[LOG_LINE_MAX + 128]; ///< The line being printed, as far as _serialOutSent
    size_t _serialOutLength = 0, _serialOutSent = 0;

    // Files
    SemaphoreHandle_t _blockMutex; ///< _block, _blockUsed
    SemaphoreHandle_t _filesMutex; ///< The files and what is known about them. Taken before _blockMutex.
    char *_block = nullptr;        ///< Lines waiting to be written
    char *_writing = nullptr;      ///< The block being written
    size_t _blockUsed = 0;
    bool _blockTouched = false;
    uint32_t _fileDropped = 0;
    uint32_t _fileMissing = 0; ///< Of them: not yet told in the file
    uint8_t _fileOnLevel = 0;  ///< The task's: the level it writes with; kept after a switch-off until the lines of before are written
    uint32_t _fileUntil = 0;   ///< The task's, after a switch-off: the last line to write; 0: not switched off
    std::atomic<bool> _fileCountAnew{false}; ///< The files were deleted: what was missing in them is no longer of interest
    uint32_t _firstFile = 1, _lastFile = 0; ///< Numbers of the oldest and the newest file; none if first > last
    size_t _lastFileBytes = 0;
    size_t _filesBytes = 0;
    uint32_t _fileWrites = 0;
    // The lines in the files and how many of them are errors and warnings, counted per file: a
    // file that goes takes its lines along. What a
    // start finds is counted by the task, piece by piece - nobody waits for it.
    static constexpr uint32_t FILE_SLOTS = LOG_FILE_TOTAL_BYTES / LOG_FILE_BYTES + 1;
    struct LineCounts
    {
        uint32_t lines = 0, errors = 0, warnings = 0; ///< All lines and, of them, those of the levels error and warning
    };
    LineCounts _fileLineCounts[FILE_SLOTS] = {};
    LineCounts _filesLines;
    char _writtenBefore[3] = {'\n', '\n', '\n'}; ///< The last characters written - a line may begin in one block and go on in the next
    char _countBefore[3] = {'\n', '\n', '\n'};   ///< The same for the file being counted
    static void countLines(LineCounts &counts, const char *text, size_t length, char before[3]);
    uint32_t _countFile = 1, _countUntilFile = 0; ///< Files still to be counted; none if first > until
    size_t _countOffset = 0;
    size_t _countLastBytes = 0;   ///< Of the newest file found: what it held then - what came later is counted as written
    char *_countBuffer = nullptr; ///< The task's, while it counts
    bool _filesRotating = false;  ///< The files reached their size: the oldest lines make room for new ones
    char _filesSince[24] = "";    ///< Time of the oldest line in the files, as it is written there
    uint32_t _sinceFile = 0;      ///< The file _filesSince was read from; 0: none

    // Syslog
    int _syslogSocket = -1;
    uint32_t _syslogAddress = 0; ///< 0: not known (yet)
    uint16_t _syslogPortNow = 0;
    uint32_t _syslogLookupAt = 0;
    bool _syslogIsName = false;
    String _syslogHostNow;
    String _syslogName; ///< The name of this device, as the server gets it
    std::atomic<uint32_t> _syslogSent{0}, _syslogDropped{0};
    uint32_t _syslogMissing = 0;      ///< Lines not sent that the server was not told about yet
    LogBuffer::Cursor _syslogCursor;  ///< The next line for the server: lines wait here while the network is away
    bool _syslogStarted = false;      ///< A datagram went to the present server since it was found
    uint32_t _syslogPauseUntil = 0;   ///< millis() up to which nothing is sent; 0: no pause
    enum class SyslogResult
    {
        Sent,
        Later, ///< The network does not take the line now: it is tried again
        Failed
    };

    // Web interface
    uint32_t _eventLines = 0;
    bool _wasToAdmins = false, _wasToGuests = false;
    uint32_t _adminsCovered = 0, _guestsCovered = 0; ///< Up to this line an event stream is complete

    void applySettings();
    static void _taskEntry(void *self);
    void _task();
    void replayPreviousRun();
    void serialPass();
    void filePass();
    void toFile(const LogBuffer::Line &line);
    void scanFiles();
    void countPass();
    void removeFilesLocked();
    String fileName(uint32_t number);
    void syslogPass();
    SyslogResult toSyslog(const LogBuffer::Line &line);

    esp_err_t handleRead(PsychicRequest *request);
    esp_err_t handleStatus(PsychicRequest *request);
    void statusInto(JsonObject root);
    esp_err_t handleFile(PsychicRequest *request);
    esp_err_t handleFileDelete(PsychicRequest *request);
    int allowedLevel(PsychicRequest *request);
};

#endif
