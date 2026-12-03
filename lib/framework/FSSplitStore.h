#ifndef FSSplitStore_h
#define FSSplitStore_h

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
#include <ArduinoJson.h>
#include <FS.h>
#include <functional>
#include <vector>

/**
 * Keeps one array of a settings document as a file per element instead of one file for all.
 *
 * A settings file is always written as a whole. For a document with a long array - a list of
 * devices, say - that means writing all of it for a change of one element, and the time the
 * flash is busy grows with the list. With this store only the files of the elements that
 * changed are written (found by a checksum of what each file holds), and a damaged file costs
 * one element, not the list.
 *
 * For the settings file "/config/things.json" with the array "things":
 *
 *     /config/things/_index.json   the other members of the document, the order of the elements,
 *                                  a label for each (to name one whose file is lost)
 *     /config/things/<id>.json     one element, with the other members of the document once more
 *
 * Order of writing, so that a power cut at any point leaves a state that can be read: the
 * files of new and changed elements first, the index after them, the files of removed elements
 * last. The file system itself keeps a file whole - after a power cut it is the old or the new
 * one. What such a cut leaves behind is cleaned up when the store is read at the start: a file
 * the index does not name is removed (an element that was being added, or one whose file was
 * not removed yet). Should the index be lost or damaged, the elements are collected from the
 * directory - also when the single file is still there: the index is the last file of the
 * first write, so an index that is there but unreadable says that the store was split.
 *
 * The single file is not touched: an older firmware finds in it the state of the day the
 * store was split. If that firmware changes it, the store takes it over at the next start
 * (the index holds size and checksum of the single file as it was).
 *
 * Not thread safe: FSPersistence calls it under its write lock.
 */
class FSSplitStore
{
public:
    /// What a person calls an element - kept in the index, to name an element whose file is lost
    using Labeler = std::function<String(JsonVariantConst element)>;

    /// An element that is lost: the index names it, its file could not be read
    struct Unreadable
    {
        String id;
        String label; ///< Empty without a labeler
    };

    /**
     * @param fs              File system
     * @param singleFilePath  The settings file as one file ("/config/things.json")
     * @param arrayKey        The array of the document that is split
     * @param idKey           The member of an element that names it: a number or a string of
     *                        letters, digits, '-' and '_', unique in the array
     */
    FSSplitStore(FS *fs, const char *singleFilePath, const char *arrayKey, const char *idKey);

    /**
     * Read the document from the files.
     *
     * @return false if there is nothing to read from: the caller reads the single file (it is
     *         not split yet, or an older firmware has changed it), the next save() splits it.
     */
    bool load(JsonDocument &document);

    /**
     * Write what has changed in the document since the files were read or written.
     *
     * @param filesWritten  The number of files written, if wanted
     * @return false if a file could not be written, or an element has no usable id
     */
    bool save(JsonDocument &document, size_t *filesWritten = nullptr);

    /// Name the elements for people. Set before load().
    void setLabeler(Labeler labeler)
    {
        _labeler = labeler;
    }

    /// The elements whose file could not be read, until they are acknowledged
    const std::vector<Unreadable> &unreadable() const
    {
        return _unreadable;
    }

    /// The time the last save() spent in the file system, in milliseconds
    uint32_t lastFileMs() const
    {
        return (uint32_t)(_fileUs / 1000);
    }

    /// The number of element files on flash
    size_t elements() const
    {
        return _entries.size();
    }

    /// Forget the elements that could not be read; the next save() removes their files.
    void acknowledgeUnreadable();

private:
    struct Entry
    {
        String id;
        uint32_t crc; ///< Checksum of what the file of the element holds
    };

    FS *_fs;
    String _singlePath;
    String _directory;
    String _indexPath;
    const char *_arrayKey;
    const char *_idKey;

    std::vector<Entry> _entries;     ///< The element files on flash
    std::vector<Unreadable> _unreadable; ///< Elements that are lost: named by the index, file not readable
    Labeler _labeler;
    uint32_t _indexCrc = 0;          ///< Checksum of the index on flash
    bool _hasIndex = false;
    bool _sweep = true;              ///< Remove the files nobody names with the next save() (load() does it itself when it has an index)
    bool _directoryMade = false;     ///< The directory is there
    int64_t _fileUs = 0;             ///< Time the last save() spent in the file system
    bool _hasSingle = false;         ///< The single file exists, with ...
    uint32_t _singleSize = 0;        ///< ... this size and ...
    uint32_t _singleCrc = 0;         ///< ... this checksum

    String elementPath(const String &id) const;
    Entry *entry(const String &id);
    void addUnreadable(const String &id, const String &label);
    bool isUnreadable(const String &id) const;
    bool loadElement(const String &id, JsonArray &array, JsonDocument *meta);
    bool loadFromDirectory(JsonDocument &document);
    void fingerprintSingleFile();
    bool singleFileReadable();
    void sweep(const std::vector<String> &ids);
    bool writeFile(const String &path, const char *content, size_t length);
    char *readFile(const String &path, size_t &length);

    static bool usableId(const String &id);
    static bool contains(const std::vector<String> &ids, const String &id);
};

#endif // end FSSplitStore_h
