#pragma once

/**
 *   ESP32 SvelteKit
 *
 *   A simple, secure and extensible framework for IoT projects for ESP32 platforms
 *   with responsive Sveltekit front-end built with TailwindCSS and DaisyUI.
 *   https://github.com/theelims/ESP32-sveltekit
 *
 *   Copyright (C) 2025 theelims
 *   Copyright (C) 2026 hmbacher
 *
 *   All Rights Reserved. This software may be modified and distributed under
 *   the terms of the LGPL v3 license. See the LICENSE file for details.
 **/

#include <Arduino.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>

/**
 * @brief Why a query of GitHub failed
 *
 * "Not reachable" and "request limit used up" call for different things - check the internet
 * connection, or wait - so they are told apart: without a connection there is no HTTP status at all,
 * and GitHub marks a used-up limit in its answer.
 */
enum class GitHubFailure : uint8_t
{
    NONE,         ///< The query succeeded
    UNREACHABLE,  ///< No connection to GitHub: no internet, DNS, firewall, TLS
    RATE_LIMITED, ///< GitHub answered: the limit of requests (60 an hour per public address) is used up
    REFUSED,      ///< GitHub answered with another HTTP error
    BAD_ANSWER    ///< GitHub answered, but the answer was cut off or could not be read
};

/**
 * @brief What went wrong in a query of GitHub
 */
struct GitHubQueryError
{
    GitHubFailure failure = GitHubFailure::NONE;
    int httpCode = 0;     ///< HTTP status of GitHub's answer, 0 if there was none
    uint32_t retryAt = 0; ///< RATE_LIMITED: Unix time from which GitHub answers again, 0 if it did not say

    const char *code() const; ///< For the API: "unreachable", "rate_limited", "refused", "bad_answer"
    String message() const;   ///< A sentence for the user
};

/**
 * @brief Structure to hold GitHub release information
 */
struct GitHubReleaseInfo
{
    String version;         ///< Release version (without 'v' prefix)
    String name;            ///< Release name from GitHub
    String downloadUrl;     ///< URL to download the .bin file
    bool valid;             ///< Whether the release info is valid
    GitHubQueryError error; ///< Why it is not valid

    GitHubReleaseInfo() : valid(false) {}
};

/**
 * @brief Service for querying GitHub releases
 * 
 * Provides functionality to query GitHub API for latest releases
 * and extract version information and download URLs.
 */
class GitHubReleaseService
{
public:
    /**
     * @brief Query GitHub API for latest release
     * 
     * Makes an HTTPS request to GitHub API and parses the response
     * to extract version and download URL information.
     * 
     * @param repoOwner GitHub repository owner (e.g., "hmbacher")
     * @param repoName GitHub repository name (e.g., "genius-gateway")
     * @param userAgent User agent string for the request
     * @param useInsecure If true, skip SSL certificate verification (default: false)
     * @return GitHubReleaseInfo Structure containing release information
     */
    static GitHubReleaseInfo queryLatestRelease(
        const String &repoOwner,
        const String &repoName,
        const String &userAgent,
        bool useInsecure = false);

    /**
     * @brief Query GitHub API for all releases
     * 
     * Makes an HTTPS request to GitHub API and returns raw JSON response
     * containing all releases.
     * 
     * @param repoOwner GitHub repository owner
     * @param repoName GitHub repository name
     * @param userAgent User agent string for the request
     * @param useInsecure If true, skip SSL certificate verification (default: false)
     * @param jsonResponse Output parameter for the JSON response string
     * @param error If given: why the query failed
     * @return true if query was successful, false otherwise
     */
    static bool queryAllReleases(
        const String &repoOwner,
        const String &repoName,
        const String &userAgent,
        bool useInsecure,
        String &jsonResponse,
        GitHubQueryError *error = nullptr);

    /**
     * @brief Compare two semantic versions
     * 
     * Compares version strings in format "major.minor.patch"
     * 
     * @param current Current version string
     * @param latest Latest version string
     * @return true if latest > current, false otherwise
     */
    static bool isNewerVersion(const String &current, const String &latest);

    /**
     * @brief The breaking changes a release names in its notes
     *
     * A breaking change is written as a GitHub alert of the kind CAUTION - a quote whose first
     * line is "> [!CAUTION]" -, one alert per breaking change, and that kind of alert is used for
     * nothing else. Each alert found is added to `out` as a string: its Markdown text without
     * the quote marks and without the line that names the kind.
     *
     * @param notes Body of the release (Markdown), may be nullptr
     * @param out Array the texts are added to
     */
    static void breakingChanges(const char *notes, JsonArray out);

    /**
     * @brief The releases after `current` up to `latest` that name breaking changes
     *
     * An update skips the releases in between, and their breaking changes apply all the same.
     * Queries all releases once.
     *
     * @param versions Output: their tags, oldest first, separated by ", " - empty if there is none
     * @return false if the query failed
     */
    static bool queryBreakingVersions(
        const String &repoOwner,
        const String &repoName,
        const String &userAgent,
        const String &current,
        const String &latest,
        String &versions);

private:
    static constexpr const char *TAG = "GitHubRelease";
    static constexpr const char *GITHUB_API_RELEASES_LATEST_URL = "https://api.github.com/repos/%s/%s/releases/latest";
    static constexpr const char *GITHUB_API_RELEASES_ALL_URL = "https://api.github.com/repos/%s/%s/releases";
};
