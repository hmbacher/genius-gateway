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

#include <FSSplitStore.h>
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_rom_crc.h"
#include "esp_timer.h"
#include <fcntl.h>
#include <unistd.h>

static const char *TAG = "FSSplitStore";

#define SPLIT_INDEX_NAME "_index.json"
#define SPLIT_FORMAT 1

/// The name of a directory entry without its path (the core has returned both over time)
static String baseName(File &file)
{
    String name = file.name();
    const int slash = name.lastIndexOf('/');
    return slash >= 0 ? name.substring(slash + 1) : name;
}

static char *allocate(size_t size)
{
    return (char *)heap_caps_malloc_prefer(size, 2, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT, MALLOC_CAP_8BIT);
}

FSSplitStore::FSSplitStore(FS *fs, const char *singleFilePath, const char *arrayKey, const char *idKey) : _fs(fs),
                                                                                                         _singlePath(singleFilePath),
                                                                                                         _arrayKey(arrayKey),
                                                                                                         _idKey(idKey)
{
    // "/config/things.json" -> "/config/things"
    _directory = _singlePath;
    const int dot = _directory.lastIndexOf('.');
    if (dot > _directory.lastIndexOf('/'))
    {
        _directory.remove(dot);
    }
    else
    {
        _directory += ".d";
    }
    _indexPath = _directory + "/" SPLIT_INDEX_NAME;
}

bool FSSplitStore::usableId(const String &id)
{
    if (id.length() == 0 || id.length() > 32 || id[0] == '_')
    {
        return false;
    }
    for (size_t i = 0; i < id.length(); i++)
    {
        const char c = id[i];
        if (!isalnum((unsigned char)c) && c != '-' && c != '_')
        {
            return false;
        }
    }
    return true;
}

bool FSSplitStore::contains(const std::vector<String> &ids, const String &id)
{
    for (const String &other : ids)
    {
        if (other == id)
        {
            return true;
        }
    }
    return false;
}

String FSSplitStore::elementPath(const String &id) const
{
    return _directory + "/" + id + ".json";
}

FSSplitStore::Entry *FSSplitStore::entry(const String &id)
{
    for (Entry &e : _entries)
    {
        if (e.id == id)
        {
            return &e;
        }
    }
    return nullptr;
}

bool FSSplitStore::isUnreadable(const String &id) const
{
    for (const Unreadable &lost : _unreadable)
    {
        if (lost.id == id)
        {
            return true;
        }
    }
    return false;
}

void FSSplitStore::addUnreadable(const String &id, const String &label)
{
    if (!isUnreadable(id))
    {
        _unreadable.push_back({id, label});
    }
}

void FSSplitStore::acknowledgeUnreadable()
{
    _unreadable.clear();
    _sweep = true;
}

// The files are read and written with open() / read() / write(), not through the File class of
// the core: that looks a file up three times for one open (stat, fopen, fstat), and a lookup in
// a directory of fifty files is the expensive part of reading or writing a small file.

char *FSSplitStore::readFile(const String &path, size_t &length)
{
    const String native = String(_fs->mountpoint()) + path;
    const int fd = ::open(native.c_str(), O_RDONLY);
    if (fd < 0)
    {
        return nullptr;
    }
    char *content = nullptr;
    const off_t size = ::lseek(fd, 0, SEEK_END);
    if (size >= 0 && ::lseek(fd, 0, SEEK_SET) == 0)
    {
        length = size;
        content = allocate(length + 1);
        if (content != nullptr && ::read(fd, content, length) != (ssize_t)length)
        {
            free(content);
            content = nullptr;
        }
    }
    ::close(fd);
    return content;
}

bool FSSplitStore::writeFile(const String &path, const char *content, size_t length)
{
    const int64_t started = esp_timer_get_time();
    const String native = String(_fs->mountpoint()) + path;
    const int fd = ::open(native.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0666);
    bool written = false;
    if (fd >= 0)
    {
        written = ::write(fd, content, length) == (ssize_t)length;
        written = (::close(fd) == 0) && written;
    }
    _fileUs += esp_timer_get_time() - started;
    return written;
}

void FSSplitStore::fingerprintSingleFile()
{
    _hasSingle = false;
    _singleSize = 0;
    _singleCrc = 0;
    File file = _fs->open(_singlePath, "r");
    if (!file || file.isDirectory())
    {
        return;
    }
    char *chunk = allocate(4096);
    if (chunk != nullptr)
    {
        size_t read;
        while ((read = file.read((uint8_t *)chunk, 4096)) > 0)
        {
            _singleCrc = esp_rom_crc32_le(_singleCrc, (const uint8_t *)chunk, read);
            _singleSize += read;
        }
        free(chunk);
        _hasSingle = true;
    }
    file.close();
}

bool FSSplitStore::singleFileReadable()
{
    size_t length = 0;
    char *content = readFile(_singlePath, length);
    if (content == nullptr)
    {
        return false;
    }
    // Only the question whether it is a document with the array - not its content
    JsonDocument filter;
    filter[_arrayKey][0][_idKey] = true;
    JsonDocument document;
    const DeserializationError error =
        deserializeJson(document, (const char *)content, length, DeserializationOption::Filter(filter));
    free(content);
    return error == DeserializationError::Ok && document[_arrayKey].is<JsonArray>();
}

bool FSSplitStore::loadElement(const String &id, JsonArray &array, JsonDocument *meta)
{
    size_t length = 0;
    char *content = readFile(elementPath(id), length);
    if (content == nullptr)
    {
        return false;
    }
    const uint32_t crc = esp_rom_crc32_le(0, (const uint8_t *)content, length);
    JsonDocument element;
    const DeserializationError error = deserializeJson(element, (const char *)content, length);
    free(content);
    if (error != DeserializationError::Ok || !element["item"].is<JsonObject>() ||
        element["item"][_idKey].as<String>() != id)
    {
        return false;
    }
    array.add(element["item"]);
    if (meta != nullptr && meta->isNull())
    {
        meta->set(element["meta"]);
    }
    _entries.push_back({id, crc});
    return true;
}

bool FSSplitStore::loadFromDirectory(JsonDocument &document)
{
    File directory = _fs->open(_directory);
    if (!directory || !directory.isDirectory())
    {
        return false;
    }
    std::vector<String> ids;
    File file;
    while ((file = directory.openNextFile()))
    {
        String name = baseName(file);
        file.close();
        if (name.endsWith(".json") && name != SPLIT_INDEX_NAME)
        {
            ids.push_back(name.substring(0, name.length() - 5));
        }
    }
    directory.close();
    if (ids.empty())
    {
        return false;
    }

    ESP_LOGE(TAG, "%s is missing or damaged: collecting the elements from %s (their order is lost).", _indexPath.c_str(),
             _directory.c_str());
    JsonDocument meta;
    JsonArray array = document[_arrayKey].to<JsonArray>();
    for (const String &id : ids)
    {
        if (!loadElement(id, array, &meta))
        {
            ESP_LOGE(TAG, "%s could not be read.", elementPath(id).c_str());
            addUnreadable(id, String());
        }
    }
    for (JsonPair member : meta.as<JsonObject>())
    {
        document[member.key()] = member.value();
    }
    return true;
}

bool FSSplitStore::load(JsonDocument &document)
{
    _entries.clear();
    _unreadable.clear();
    _indexCrc = 0;
    _hasIndex = false;
    _sweep = true;
    _directoryMade = false;
    fingerprintSingleFile();

    JsonDocument index;
    size_t length = 0;
    char *content = readFile(_indexPath, length);
    const bool indexThere = content != nullptr;
    bool indexRead = false;
    if (content != nullptr)
    {
        indexRead = deserializeJson(index, (const char *)content, length) == DeserializationError::Ok &&
                    index["order"].is<JsonArray>();
        if (indexRead)
        {
            _indexCrc = esp_rom_crc32_le(0, (const uint8_t *)content, length);
        }
        free(content);
    }

    if (!indexRead)
    {
        // An index that is there but cannot be read: the store was split once - the index is the
        // last file of the first write -, so the files of the elements are the current state and
        // the single file, if there is one, is the old one it was split from.
        if (indexThere && loadFromDirectory(document))
        {
            return true;
        }
        // No index: not split yet, or the split was never completed - then the single file is the
        // source if there is one, the directory otherwise
        return _hasSingle ? false : loadFromDirectory(document);
    }

    if (_hasSingle && !(index["single"]["size"] == _singleSize && index["single"]["crc"] == _singleCrc))
    {
        if (singleFileReadable())
        {
            ESP_LOGW(TAG, "%s is not the file the store was split from - an older firmware has written it. Taking it over.",
                     _singlePath.c_str());
            _indexCrc = 0;
            return false;
        }
        // Not a list at all: the files are the better source. The index notes the file as it is
        // now with the next write, and the question is not asked again.
        ESP_LOGE(TAG, "%s has changed but cannot be read - keeping the files in %s.", _singlePath.c_str(),
                 _directory.c_str());
    }
    _hasIndex = true;

    for (JsonPair member : index["meta"].as<JsonObject>())
    {
        document[member.key()] = member.value();
    }
    JsonArray array = document[_arrayKey].to<JsonArray>();
    for (JsonVariant id : index["order"].as<JsonArray>())
    {
        const String name = id.as<String>();
        if (!usableId(name) || !loadElement(name, array, nullptr))
        {
            ESP_LOGE(TAG, "%s could not be read.", elementPath(name).c_str());
            addUnreadable(name, index["labels"][name] | "");
        }
    }
    for (JsonVariant lost : index["unreadable"].as<JsonArray>())
    {
        addUnreadable(lost["id"] | "", lost["label"] | "");
    }

    // Files the index does not name are what a write left behind that did not get to its end
    // (power cut, crash): new elements written before the index was, or elements that went and
    // whose files were not removed yet. Removed now, not with the next write - which may be far
    // away, and until then they would count as elements should the index ever be lost.
    std::vector<String> ids;
    for (JsonVariant id : index["order"].as<JsonArray>())
    {
        ids.push_back(id.as<String>());
    }
    sweep(ids);
    _sweep = false;
    return true;
}

void FSSplitStore::sweep(const std::vector<String> &ids)
{
    File directory = _fs->open(_directory);
    if (!directory || !directory.isDirectory())
    {
        return;
    }
    std::vector<String> strays;
    File file;
    while ((file = directory.openNextFile()))
    {
        String name = baseName(file);
        file.close();
        if (name == SPLIT_INDEX_NAME)
        {
            continue;
        }
        const String id = name.endsWith(".json") ? name.substring(0, name.length() - 5) : String();
        // The file of an element that could not be read stays until that is acknowledged
        if (id.length() == 0 || (!contains(ids, id) && !isUnreadable(id)))
        {
            strays.push_back(name);
        }
    }
    directory.close();
    for (const String &name : strays)
    {
        ESP_LOGW(TAG, "Removing %s/%s: no element of the list.", _directory.c_str(), name.c_str());
        _fs->remove(_directory + "/" + name);
    }
}

bool FSSplitStore::save(JsonDocument &document, size_t *filesWritten)
{
    size_t written = 0;
    if (filesWritten != nullptr)
    {
        *filesWritten = 0;
    }
    JsonArray array = document[_arrayKey].as<JsonArray>();

    // The ids first: nothing is written for a list that cannot be told apart by them
    std::vector<String> ids;
    ids.reserve(array.size());
    for (JsonVariant element : array)
    {
        const String id = element[_idKey].as<String>();
        if (!usableId(id) || contains(ids, id))
        {
            ESP_LOGE(TAG, "%s: element with the unusable or repeated id '%s' - nothing written.", _directory.c_str(),
                     id.c_str());
            return false;
        }
        ids.push_back(id);
    }

    // What the document holds beside the array goes into the index and into every element file
    JsonDocument metaDocument;
    JsonObject meta = metaDocument.to<JsonObject>();
    for (JsonPair member : document.as<JsonObject>())
    {
        if (strcmp(member.key().c_str(), _arrayKey) != 0)
        {
            meta[member.key()] = member.value();
        }
    }
    String metaJson;
    serializeJson(meta, metaJson);

    _fileUs = 0;
    if (!_directoryMade)
    {
        if (!_fs->exists(_directory))
        {
            _fs->mkdir(_directory);
        }
        _directoryMade = true;
    }

    // 1. new and changed elements
    bool ok = true;
    size_t capacity = metaJson.length() + 8192;
    char *buffer = allocate(capacity);
    size_t i = 0;
    for (JsonVariant element : array)
    {
        const String &id = ids[i++];
        // Every element is serialized to see whether it changed - once, not measured first: with
        // a long list that is most of the time a write takes. The serializer stops when the
        // buffer is full; an element that ends with room to spare is complete.
        size_t length = 0;
        while (buffer != nullptr)
        {
            const size_t head = snprintf(buffer, capacity, "{\"meta\":%s,\"item\":", metaJson.c_str());
            const size_t room = head + 2 < capacity ? capacity - head - 2 : 0;
            const size_t body = room > 0 ? serializeJson(element, buffer + head, room) : 0;
            if (room > 0 && body + 1 < room)
            {
                length = head + body;
                buffer[length++] = '}';
                break;
            }
            free(buffer);
            capacity *= 2;
            buffer = allocate(capacity);
        }
        if (buffer == nullptr)
        {
            ESP_LOGE(TAG, "No memory to write %s.", elementPath(id).c_str());
            return false;
        }

        const uint32_t crc = esp_rom_crc32_le(0, (const uint8_t *)buffer, length);
        Entry *known = entry(id);
        if (known != nullptr && known->crc == crc)
        {
            continue;
        }
        if (!writeFile(elementPath(id), buffer, length))
        {
            ESP_LOGE(TAG, "%s could not be written.", elementPath(id).c_str());
            ok = false;
            continue;
        }
        written++;
        if (known != nullptr)
        {
            known->crc = crc;
        }
        else
        {
            _entries.push_back({id, crc});
        }
    }
    free(buffer);
    if (filesWritten != nullptr)
    {
        *filesWritten = written;
    }
    if (!ok)
    {
        return false; // the index still names what is complete on flash
    }

    // 2. the index
    JsonDocument index;
    index["format"] = SPLIT_FORMAT;
    index["meta"] = meta;
    JsonArray order = index["order"].to<JsonArray>();
    for (const String &id : ids)
    {
        order.add(id);
    }
    if (_hasSingle)
    {
        index["single"]["size"] = _singleSize;
        index["single"]["crc"] = _singleCrc;
    }
    if (_labeler)
    {
        JsonObject labels = index["labels"].to<JsonObject>();
        size_t l = 0;
        for (JsonVariant element : array)
        {
            labels[ids[l++]] = _labeler(element);
        }
    }
    if (!_unreadable.empty())
    {
        JsonArray unreadable = index["unreadable"].to<JsonArray>();
        for (const Unreadable &lost : _unreadable)
        {
            JsonObject entry = unreadable.add<JsonObject>();
            entry["id"] = lost.id;
            entry["label"] = lost.label;
        }
    }
    String indexJson;
    serializeJson(index, indexJson);
    const uint32_t indexCrc = esp_rom_crc32_le(0, (const uint8_t *)indexJson.c_str(), indexJson.length());
    if (!_hasIndex || indexCrc != _indexCrc)
    {
        if (!writeFile(_indexPath, indexJson.c_str(), indexJson.length()))
        {
            ESP_LOGE(TAG, "%s could not be written.", _indexPath.c_str());
            return false;
        }
        _hasIndex = true;
        _indexCrc = indexCrc;
        written++;
        if (filesWritten != nullptr)
        {
            *filesWritten = written;
        }
    }

    // 3. the files of the elements that are gone
    for (size_t e = _entries.size(); e-- > 0;)
    {
        if (!contains(ids, _entries[e].id))
        {
            const int64_t started = esp_timer_get_time();
            _fs->remove(elementPath(_entries[e].id));
            _fileUs += esp_timer_get_time() - started;
            _entries.erase(_entries.begin() + e);
        }
    }
    if (_sweep)
    {
        const int64_t started = esp_timer_get_time();
        sweep(ids);
        _fileUs += esp_timer_get_time() - started;
        _sweep = false;
    }
    return true;
}
