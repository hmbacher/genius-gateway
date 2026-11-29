#pragma once

/**
 *   ESP32 SvelteKit
 *
 *   A simple, secure and extensible framework for IoT projects for ESP32 platforms
 *   with responsive Sveltekit front-end built with TailwindCSS and DaisyUI.
 *   https://github.com/theelims/ESP32-sveltekit
 *
 *   Copyright (C) 2026 hmbacher
 *
 *   All Rights Reserved. This software may be modified and distributed under
 *   the terms of the LGPL v3 license. See the LICENSE file for details.
 **/

#include <Arduino.h>

/**
 * @brief Checks of MQTT topics a user sets, the same rules the web interface applies
 *
 * A topic the device publishes to must not contain the wildcards '+' or '#': a broker closes the
 * connection of a client that publishes to one - and the device, publishing again on every
 * reconnect, would never stay connected. The web interface checks the rules below before it saves;
 * a settings endpoint must check them as well, as its API can be used without the interface.
 */
namespace MqttTopic
{
    inline bool _allowedChar(char c)
    {
        return isalnum((unsigned char)c) || c == '-' || c == '_' || c == '.' || c == '/';
    }

    /**
     * A topic path to publish to: 1 to maxLen characters out of letters, digits, '-', '_', '.' and
     * '/'; no '/' at the start or the end and no empty level ('//').
     */
    inline bool isPublishPath(const String &topic, size_t maxLen = 64)
    {
        if (topic.length() < 1 || topic.length() > maxLen)
            return false;
        for (size_t i = 0; i < topic.length(); i++)
            if (!_allowedChar(topic[i]))
                return false;
        return !topic.startsWith("/") && !topic.endsWith("/") && topic.indexOf("//") < 0;
    }

    /// A discovery prefix: a publish path that may end with '/' (Home Assistant: "homeassistant/")
    inline bool isDiscoveryPrefix(const String &prefix, size_t maxLen = 64)
    {
        if (prefix.length() > maxLen)
            return false;
        String path = prefix.endsWith("/") ? prefix.substring(0, prefix.length() - 1) : prefix;
        return isPublishPath(path, maxLen);
    }

    /**
     * Whether a settings update comes from the device's own settings file (FSPersistence passes the
     * file path, an HTTP endpoint its service path). A stored value that fails a check is replaced by
     * its default then - refusing the whole file would reset every other setting with it.
     */
    inline bool fromSettingsFile(const String &originId)
    {
        return originId.startsWith("/config/");
    }
}
