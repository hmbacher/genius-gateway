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

#include <FactoryResetService.h>
#include <LogService.h>
#include <DeferredWriter.h>
#include <vector>

using namespace std::placeholders;

FactoryResetService::FactoryResetService(PsychicHttpServer *server,
                                         FS *fs,
                                         SecurityManager *securityManager) : _server(server),
                                                                             fs(fs),
                                                                             _securityManager(securityManager)
{
}

void FactoryResetService::begin()
{
    _server->on(FACTORY_RESET_SERVICE_PATH,
                HTTP_POST,
                _securityManager->wrapRequest(std::bind(&FactoryResetService::handleRequest, this, _1), AuthenticationPredicates::IS_ADMIN));

    ESP_LOGV(SVK_TAG, "Registered POST endpoint: %s", FACTORY_RESET_SERVICE_PATH);
}

esp_err_t FactoryResetService::handleRequest(PsychicRequest *request)
{
    request->reply(200);
    factoryReset();

    return ESP_OK;
}

/// Remove what a directory holds: its files, and its directories with what they hold
static void removeContent(FS *fs, const String &directoryPath)
{
    std::vector<String> files;
    std::vector<String> directories;
    File directory = fs->open(directoryPath);
    if (!directory || !directory.isDirectory())
    {
        return;
    }
    File file;
    while ((file = directory.openNextFile()))
    {
        (file.isDirectory() ? directories : files).push_back(file.path());
        file.close();
    }
    directory.close();
    for (const String &path : files)
    {
        fs->remove(path);
    }
    for (const String &path : directories)
    {
        removeContent(fs, path);
        fs->rmdir(path);
    }
}

/**
 * Deletes everything in the config directory - the settings files, and the directories of the
 * settings that are kept as a file per element (FSPersistence::setSplit()).
 */
void FactoryResetService::factoryReset()
{
    // Nothing that is pending may be written back after the files are gone
    DeferredWriter::disable();
    removeContent(fs, FS_CONFIG_DIRECTORY);
    removeContent(fs, LOG_FILE_DIR); // the log files tell about the installation that is given up here
    RestartService::restartNow();
}
