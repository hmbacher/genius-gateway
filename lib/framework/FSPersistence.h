#ifndef FSPersistence_h
#define FSPersistence_h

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

#include <StatefulService.h>
#include <FS.h>
#include <DeferredWriter.h>
#include <FSSplitStore.h>
#include <atomic>
#include <functional>
#include <memory>
#include <type_traits>
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

/// Who writes a change of the state to the file - see FSPersistence::setWriteModeResolver()
enum class FSWriteMode
{
    NOW,             ///< The task that changed the state writes, before it goes on (the default)
    DEFERRED,        ///< The writer task writes, at the latest when the deadline is up
    DEFERRED_AT_ONCE ///< The writer task writes at once
};

template <class T>
class FSPersistence : public DeferredWritable
{
public:
    /// Decides for a change, by its origin (and by the task that calls it), who writes it
    using WriteModeResolver = std::function<FSWriteMode(const String &originId)>;

    FSPersistence(JsonStateReader<T> stateReader,
                  JsonStateUpdater<T> stateUpdater,
                  StatefulService<T> *statefulService,
                  FS *fs,
                  const char *filePath) : _stateReader(stateReader),
                                          _stateUpdater(stateUpdater),
                                          _statefulService(statefulService),
                                          _fs(fs),
                                          _filePath(filePath),
                                          _updateHandlerId(0),
                                          _writeMutex(xSemaphoreCreateMutex())
    {
        enableUpdateHandler();
    }

    /**
     * Keep the elements of one array of the state in a file each instead of the whole state in
     * one file: a change of one element then writes one small file (see FSSplitStore.h). The
     * single file stays where it is, as it was - for an older firmware. Call before
     * readFromFS().
     *
     * @param arrayKey  The array of the JSON document of the state that is split
     * @param idKey     The member of an element that names it (unique in the array)
     * @param labeler   What a person calls an element, to name one that is lost (optional)
     */
    void setSplit(const char *arrayKey, const char *idKey, FSSplitStore::Labeler labeler = nullptr)
    {
        _split.reset(new FSSplitStore(_fs, _filePath, arrayKey, idKey));
        _split->setLabeler(labeler);
    }

    /// With setSplit(): the elements that are lost because their file could not be read
    std::vector<FSSplitStore::Unreadable> unreadableElements()
    {
        std::vector<FSSplitStore::Unreadable> lost;
        if (_split)
        {
            xSemaphoreTake(_writeMutex, portMAX_DELAY);
            lost = _split->unreadable();
            xSemaphoreGive(_writeMutex);
        }
        return lost;
    }

    /// With setSplit(): the loss has been seen. The elements are forgotten and their files removed.
    void acknowledgeUnreadableElements()
    {
        if (_split)
        {
            xSemaphoreTake(_writeMutex, portMAX_DELAY);
            _split->acknowledgeUnreadable();
            xSemaphoreGive(_writeMutex);
            writeToFS();
        }
    }

    void readFromFS()
    {
        if (_split)
        {
            JsonDocument jsonDocument;
            const int64_t started = esp_timer_get_time();
            if (_split->load(jsonDocument))
            {
                const unsigned long readMs = (unsigned long)((esp_timer_get_time() - started) / 1000);
                JsonObject jsonObject = jsonDocument.as<JsonObject>();
                _statefulService->updateWithoutPropagation(jsonObject, _stateUpdater, _filePath);
                ESP_LOGI("FSPersistence", "%s: %u files read in %lu ms, state set up in %lu ms.", _filePath,
                         (unsigned)_split->elements(), readMs,
                         (unsigned long)((esp_timer_get_time() - started) / 1000) - readMs);
                return;
            }
            // Not split yet (or an older firmware has changed the single file): read the single
            // file below, the write after it splits it
        }

        File settingsFile = _fs->open(_filePath, "r");

        if (settingsFile)
        {
            JsonDocument jsonDocument;
            DeserializationError error = deserializeJson(jsonDocument, settingsFile);
            if (error == DeserializationError::Ok && jsonDocument.is<JsonObject>())
            {
                JsonObject jsonObject = jsonDocument.as<JsonObject>();
                _statefulService->updateWithoutPropagation(jsonObject, _stateUpdater, _filePath);
                settingsFile.close();
                if (_split)
                {
                    writeToFS();
                }
                return;
            }
            settingsFile.close();
        }

        // If we reach here we have not been successful in loading the config and hard-coded defaults are now applied.
        // The settings are then written back to the file system so the defaults persist between resets. This last step is
        // required as in some cases defaults contain randomly generated values which would otherwise be modified on reset.
        applyDefaults();
        writeToFS();
    }

    /// Write the state to the file now, from the calling task.
    bool writeToFS()
    {
        // create and populate a new json object
        JsonDocument jsonDocument;
        JsonObject jsonObject = jsonDocument.to<JsonObject>();
        uint32_t sequence = 0;
        uint32_t change = 0;
        bool read = false;

        // With a writer task in play the state is only COPIED under its lock and the JSON is built
        // from the copy: building it under the lock keeps every task that needs the state waiting
        // (233 ms for a list of 50 devices of 185 KB, against 6.5 ms for the copy). Needs external
        // RAM for the copy - without it, and for a state that cannot be copied, as before.
        if constexpr (std::is_copy_constructible<T>::value)
        {
            if (_writeModeResolver && psramFound())
            {
                std::unique_ptr<T> copy;
                _statefulService->read([&](T &state)
                                       {
                                           sequence = ++_stateSequence;
                                           change = _changes.load();
                                           copy.reset(new T(state));
                                       });
                _stateReader(*copy, jsonObject);
                read = true;
            }
        }
        if (!read)
        {
            _statefulService->read([&](T &state)
                                   {
                                       sequence = ++_stateSequence;
                                       change = _changes.load();
                                       _stateReader(state, jsonObject);
                                   });
        }

        return writeDocument(jsonDocument, sequence, change);
    }

    /**
     * Have changes written by the writer task (see DeferredWriter.h) instead of by the task that
     * made them. The resolver is asked for every change and says who writes it; it is called in
     * the task that made the change, so it can decide by the task as well as by the origin.
     * Without a resolver - the default - every change is written at once by its task.
     *
     * @param resolver    FSWriteMode for a change with this origin
     * @param maxDelayMs  The deadline of FSWriteMode::DEFERRED: written at the latest this long
     *                    after the first change that is not on flash yet
     */
    void setWriteModeResolver(WriteModeResolver resolver, uint32_t maxDelayMs = 5000)
    {
        deferredMaxDelayMs = maxDelayMs;
        if (resolver)
        {
            DeferredWriter::add(this);
        }
        _writeModeResolver = resolver;
    }

    /**
     * Note a change of the state that another task is going to announce (callUpdateHandlers())
     * and write - an import answers its request first and writes afterwards. From here on the
     * change counts as not written: a restart in between writes it (DeferredWriter::flush())
     * or waits for the write that is under way, instead of cutting it off.
     */
    void noteChange()
    {
        DeferredWriter::add(this);
        _dirtyChange = ++_changes;
        DeferredWriter::markDirty(this, false);
    }

    /// The write of the writer task (and of DeferredWriter::flush()).
    bool writeDeferred(const char *why) override
    {
        // A write of another task after the change was marked has it on flash already
        if ((int32_t)(_writtenChange - _dirtyChange) >= 0)
        {
            return true;
        }
        const int64_t started = esp_timer_get_time();
        const bool written = writeToFS();
        const unsigned long ms = (unsigned long)((esp_timer_get_time() - started) / 1000);
        if (_split)
        {
            ESP_LOGI("FSPersistence", "%s %s by the writer task (%s, %lu ms, %u files in %lu ms).", _filePath,
                     written ? "written" : "NOT written", why, ms, (unsigned)_filesWritten, (unsigned long)_fileMs);
        }
        else
        {
            ESP_LOGI("FSPersistence", "%s %s by the writer task (%s, %lu ms).", _filePath, written ? "written" : "NOT written",
                     why, ms);
        }
        return written;
    }

    void disableUpdateHandler()
    {
        if (_updateHandlerId)
        {
            _statefulService->removeUpdateHandler(_updateHandlerId);
            _updateHandlerId = 0;
        }
    }

    void enableUpdateHandler()
    {
        if (!_updateHandlerId)
        {
            _updateHandlerId = _statefulService->addUpdateHandler([&](const String &originId)
                                                                  {
                                                                      const uint32_t change = ++_changes;
                                                                      const FSWriteMode mode = _writeModeResolver ? _writeModeResolver(originId)
                                                                                                                  : FSWriteMode::NOW;
                                                                      if (mode == FSWriteMode::NOW)
                                                                      {
                                                                          const int64_t started = esp_timer_get_time();
                                                                          const bool written = writeToFS();
                                                                          if (_split)
                                                                          {
                                                                              ESP_LOGI("FSPersistence", "%s %s (%s, %lu ms, %u files in %lu ms).", _filePath,
                                                                                       written ? "written" : "NOT written", originId.c_str(),
                                                                                       (unsigned long)((esp_timer_get_time() - started) / 1000),
                                                                                       (unsigned)_filesWritten, (unsigned long)_fileMs);
                                                                          }
                                                                          return;
                                                                      }
                                                                      _dirtyChange = change;
                                                                      DeferredWriter::markDirty(this, mode == FSWriteMode::DEFERRED_AT_ONCE);
                                                                  });
        }
    }

private:
    JsonStateReader<T> _stateReader;
    JsonStateUpdater<T> _stateUpdater;
    StatefulService<T> *_statefulService;
    FS *_fs;
    const char *_filePath;
    update_handler_id_t _updateHandlerId;
    SemaphoreHandle_t _writeMutex;        ///< One writer of the file at a time
    WriteModeResolver _writeModeResolver; ///< Who writes a change; none: its task, at once
    uint32_t _stateSequence = 0;          ///< Counts the states read for a write (under the lock of the state)
    uint32_t _writtenSequence = 0;        ///< The state that is on flash (under _writeMutex)
    std::atomic<uint32_t> _changes{0};    ///< Counts the changes of the state
    volatile uint32_t _dirtyChange = 0;   ///< The last change left to the writer task
    volatile uint32_t _writtenChange = 0; ///< The changes up to this one are on flash
    std::unique_ptr<FSSplitStore> _split; ///< A file per element of one array instead of one file - see setSplit()
    size_t _filesWritten = 0;             ///< With _split: the files the last write wrote (under _writeMutex)
    uint32_t _fileMs = 0;                 ///< With _split: the time the last write spent in the file system

    /**
     * Serialize a document and write it to the file. `sequence` says which state it is - counted
     * under the lock of the state, so in the order the states were read. Two writers of one file
     * go one after the other, and a writer that comes with an OLDER state than the one on flash
     * leaves the file alone: without that a slow writer overwrites the newer state another one
     * wrote meanwhile, and the flash holds what the RAM no longer has.
     */
    bool writeDocument(JsonDocument &jsonDocument, uint32_t sequence, uint32_t change)
    {
        if (_split)
        {
            bool written = true;
            xSemaphoreTake(_writeMutex, portMAX_DELAY);
            if ((int32_t)(sequence - _writtenSequence) >= 0)
            {
                mkdirs();
                written = _split->save(jsonDocument, &_filesWritten);
                _fileMs = _split->lastFileMs();
                if (written)
                {
                    _writtenSequence = sequence;
                    if ((int32_t)(change - _writtenChange) > 0)
                    {
                        _writtenChange = change;
                    }
                }
            }
            xSemaphoreGive(_writeMutex);
            return written;
        }

        // Serialize into memory and write the file in one go. Serializing straight into the file hands
        // it over in very small pieces, each a write of its own for the file system: measured on a
        // 40 KB file 1.17 s instead of 0.83 s. Without memory for the buffer, write as before.
        const size_t length = measureJson(jsonDocument);
        char *buffer = (char *)heap_caps_malloc_prefer(length + 1, 2, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT, MALLOC_CAP_8BIT);
        size_t serialized = 0;
        if (buffer != nullptr)
        {
            serialized = serializeJson(jsonDocument, buffer, length + 1);
        }

        bool written = true;
        xSemaphoreTake(_writeMutex, portMAX_DELAY);
        if ((int32_t)(sequence - _writtenSequence) >= 0)
        {
            // make directories if required
            mkdirs();

            File settingsFile = _fs->open(_filePath, "w");
            if (!settingsFile)
            {
                written = false;
            }
            else
            {
                if (buffer != nullptr)
                {
                    written = settingsFile.write((const uint8_t *)buffer, serialized) == serialized;
                }
                else
                {
                    written = serializeJson(jsonDocument, settingsFile) == length;
                }
                settingsFile.close();
            }
            if (written)
            {
                _writtenSequence = sequence;
                if ((int32_t)(change - _writtenChange) > 0)
                {
                    _writtenChange = change;
                }
            }
        }
        // else: a newer state is on flash already
        xSemaphoreGive(_writeMutex);
        free(buffer);
        return written;
    }

    // We assume we have a _filePath with format "/directory1/directory2/filename"
    // We create a directory for each missing parent
    void mkdirs()
    {
        String path(_filePath);
        int index = 0;
        while ((index = path.indexOf('/', index + 1)) != -1)
        {
            String segment = path.substring(0, index);
            if (!_fs->exists(segment))
            {
                _fs->mkdir(segment);
            }
        }
    }

protected:
    // We assume the updater supplies sensible defaults if an empty object
    // is supplied, this virtual function allows that to be changed.
    virtual void applyDefaults()
    {
        JsonDocument jsonDocument;
        JsonObject jsonObject = jsonDocument.as<JsonObject>();
        _statefulService->updateWithoutPropagation(jsonObject, _stateUpdater, _filePath);
    }
};

#endif // end FSPersistence
