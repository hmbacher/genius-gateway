/**
 * @file RadioSurveyMap.h
 * @brief Radio survey: which radio module hears which, and how well the gateway hears them
 *
 * @copyright Copyright (c) 2024-2026 Genius Gateway Project
 * @license AGPL-3.0 with Commons Clause
 *
 * This file is part of Genius Gateway.
 *
 * See https://github.com/hmbacher/genius-gateway/blob/main/LICENSE for details.
 */

#pragma once

/* Kept free of framework/Arduino dependencies on purpose, so the bookkeeping can be compiled
 * and unit-tested on the host (tests/native/test_survey.cpp). */
#include <stddef.h>
#include <stdint.h>
#include <vector>
#include "GeniusPacket.h"

#define RADIO_SURVEY_MAX_MODULES 128   ///< Radio modules the survey keeps (registered or not)
#define RADIO_SURVEY_MAX_LINKS 2048    ///< "A hears B" entries the survey keeps
#define RADIO_SURVEY_MAX_POSITIONS 160 ///< Places on the map set by hand (modules and the gateway)
#define RADIO_SURVEY_MAX_RUNS 32       ///< Alarm lines whose last guided line test is remembered

/// What is heard again within this time is the same observation: its time is not moved and
/// nothing is written to flash for it. The modules repeat their probes for a minute or so.
#define RADIO_SURVEY_REFRESH_S 120

/// The time of an observation: the clock for the user, the uptime to tell observations apart
struct RadioSurveyTime
{
    uint32_t now = 0;    ///< Epoch seconds, 0 without a valid clock
    uint32_t uptime = 0; ///< Seconds since the start of the gateway (never 0 for an observation)
};

#define RADIO_SURVEY_CHANGED 0x01    ///< Result bit: something worth writing to flash changed
#define RADIO_SURVEY_NEW_IN_RUN 0x02 ///< Result bit: first time in the guided run that is under way

/// A radio module that took part in a probe - registered in the gateway or not
struct RadioSurveyModule
{
    uint32_t sn = 0;          ///< Serial of the radio module
    uint32_t lineId = 0;      ///< Its alarm line as it named it itself (0: not known)
    uint8_t lineCode = 0;     ///< Its line setting (rotary position), valid with hasLineCode
    bool hasLineCode = false; ///< The module told its line setting
    int8_t rssi = 0;          ///< How well the gateway heard it directly, in dBm (0: never)
    uint32_t rssiTime = 0;    ///< When that was measured (epoch seconds, 0: clock was not set)
    uint32_t seen = 0;        ///< Its last probe frame (epoch seconds, 0: clock was not set)
    uint16_t run = 0;         ///< Guided run it was last heard in (not stored)
    uint32_t seenUp = 0;      ///< Uptime of its last probe frame (not stored)
    uint32_t rssiUp = 0;      ///< Uptime of the signal measurement (not stored)
};

/// "hearer hears heard": the hearer answered a probe request of the other module
struct RadioSurveyLink
{
    uint32_t hearer = 0; ///< Serial of the module that answered
    uint32_t heard = 0;  ///< Serial of the module whose request it answered
    uint32_t seen = 0;   ///< When (epoch seconds, 0: clock was not set)
    uint16_t run = 0;    ///< Guided run it was last seen in (not stored)
    uint32_t seenUp = 0; ///< Uptime it was last seen at (not stored)
};

/// A place on the map set by hand. The gateway itself is GATEWAY_ID.
struct RadioSurveyPosition
{
    uint32_t sn = 0;
    int16_t x = 0;
    int16_t y = 0;
};

/// The last guided line test of an alarm line
struct RadioSurveyRun
{
    uint32_t lineId = 0;
    uint32_t time = 0;    ///< When it ended (epoch seconds, 0: clock was not set)
    uint16_t modules = 0; ///< Modules heard in it
    uint16_t links = 0;   ///< "A hears B" entries seen in it
};

class RadioSurveyMap
{
public:
    std::vector<RadioSurveyModule> modules;
    std::vector<RadioSurveyLink> links;
    std::vector<RadioSurveyPosition> positions;
    std::vector<RadioSurveyRun> runs;
    bool locked = false;  ///< The arrangement of the map is locked against moving by hand
    bool leftOut = false; ///< Something was not kept because a list is full (not stored)

    /// A serial that names one radio module: not empty, not "all modules", not a gateway
    static bool isModule(uint32_t sn) { return sn != 0 && sn != 0xFFFFFFFFu && sn != GATEWAY_ID; }

    /// A Line-ID that names one alarm line
    static bool isLine(uint32_t lineId) { return lineId != 0 && lineId != 0xFFFFFFFFu; }

    RadioSurveyModule *find(uint32_t sn)
    {
        for (RadioSurveyModule &module : modules)
            if (module.sn == sn)
                return &module;
        return nullptr;
    }

    /**
     * @brief The gateway received a probe frame straight from a module
     *
     * @param sn       The module that transmitted the frame
     * @param rssi     Signal of the frame in dBm
     * @param when     Time of the frame
     * @param lineCode Line setting the module names in the frame, -1: none
     * @param run      Guided run under way, 0: none
     * @return RADIO_SURVEY_* bits
     */
    uint8_t gatewayHeard(uint32_t sn, int8_t rssi, RadioSurveyTime when, int lineCode = -1, uint16_t run = 0)
    {
        uint8_t result = 0;
        RadioSurveyModule *module = _touch(sn, when, run, result);
        if (module == nullptr)
            return result;

        if (lineCode >= 0 && (!module->hasLineCode || module->lineCode != (uint8_t)lineCode))
        {
            module->lineCode = (uint8_t)lineCode;
            module->hasLineCode = true;
            result |= RADIO_SURVEY_CHANGED;
        }

        if (rssi < 0)
        {
            // One measurement round keeps its best value; a later round replaces it
            const bool sameRound = module->rssi != 0 && _recent(module->rssiUp, when.uptime);
            if (!sameRound || rssi > module->rssi)
            {
                if (module->rssi != rssi)
                    result |= RADIO_SURVEY_CHANGED;
                module->rssi = rssi;
                if (!sameRound)
                {
                    if (module->rssiTime != when.now)
                        result |= RADIO_SURVEY_CHANGED;
                    module->rssiTime = when.now;
                    module->rssiUp = when.uptime;
                }
            }
        }
        return result;
    }

    /**
     * @brief A module answered the probe request of another one: it hears it
     *
     * @param hearer The module that answered
     * @param heard  The module whose request it answered
     * @param when   Time of the answer
     * @param run    Guided run under way, 0: none
     * @return RADIO_SURVEY_* bits
     */
    uint8_t heard(uint32_t hearer, uint32_t heard, RadioSurveyTime when, uint16_t run = 0)
    {
        uint8_t result = 0;
        if (!isModule(hearer) || !isModule(heard) || hearer == heard)
            return result;

        // The module that asked took part as well, even if the gateway never hears it itself
        if (_touch(hearer, when, run, result) == nullptr || _touch(heard, when, run, result) == nullptr)
            return result;

        for (RadioSurveyLink &link : links)
        {
            if (link.hearer != hearer || link.heard != heard)
                continue;
            if (!_recent(link.seenUp, when.uptime))
            {
                if (link.seen != when.now)
                    result |= RADIO_SURVEY_CHANGED;
                link.seen = when.now;
                link.seenUp = when.uptime;
            }
            if (run != 0 && link.run != run)
            {
                link.run = run;
                result |= RADIO_SURVEY_NEW_IN_RUN;
            }
            return result;
        }

        if (links.size() >= RADIO_SURVEY_MAX_LINKS)
        {
            leftOut = true;
            return result;
        }
        RadioSurveyLink link;
        link.hearer = hearer;
        link.heard = heard;
        link.seen = when.now;
        link.seenUp = when.uptime;
        link.run = run;
        links.push_back(link);
        result |= RADIO_SURVEY_CHANGED;
        if (run != 0)
            result |= RADIO_SURVEY_NEW_IN_RUN;
        return result;
    }

    /// A module of the survey named its alarm line in a frame of its own. Modules the survey
    /// does not hold are not added: a frame like that says nothing about who hears whom.
    bool learnLine(uint32_t sn, uint32_t lineId)
    {
        if (!isLine(lineId))
            return false;
        RadioSurveyModule *module = find(sn);
        if (module == nullptr || module->lineId == lineId)
            return false;
        module->lineId = lineId;
        return true;
    }

    /// Modules / links seen in the guided run
    uint16_t modulesInRun(uint16_t run) const
    {
        uint16_t count = 0;
        for (const RadioSurveyModule &module : modules)
            count += (module.run == run);
        return count;
    }

    uint16_t linksInRun(uint16_t run) const
    {
        uint16_t count = 0;
        for (const RadioSurveyLink &link : links)
            count += (link.run == run);
        return count;
    }

    /// Remember the guided line test of an alarm line that just ended (the oldest goes when full).
    /// `now`: epoch seconds, 0 without a valid clock.
    void noteRun(uint32_t lineId, uint32_t now, uint16_t run)
    {
        RadioSurveyRun entry;
        entry.lineId = lineId;
        entry.time = now;
        entry.modules = modulesInRun(run);
        entry.links = linksInRun(run);
        for (size_t i = 0; i < runs.size(); i++)
        {
            if (runs[i].lineId == lineId)
            {
                runs.erase(runs.begin() + i);
                break;
            }
        }
        if (runs.size() >= RADIO_SURVEY_MAX_RUNS)
            runs.erase(runs.begin());
        runs.push_back(entry);
    }

    /// Set the place of a module (or of the gateway) on the map
    bool setPosition(uint32_t sn, int16_t x, int16_t y)
    {
        if (sn == 0 || sn == 0xFFFFFFFFu)
            return false;
        for (RadioSurveyPosition &position : positions)
        {
            if (position.sn != sn)
                continue;
            if (position.x == x && position.y == y)
                return false;
            position.x = x;
            position.y = y;
            return true;
        }
        if (positions.size() >= RADIO_SURVEY_MAX_POSITIONS)
        {
            leftOut = true;
            return false;
        }
        RadioSurveyPosition position;
        position.sn = sn;
        position.x = x;
        position.y = y;
        positions.push_back(position);
        return true;
    }

    /// Forget every place set by hand
    bool clearPositions()
    {
        if (positions.empty())
            return false;
        positions.clear();
        return true;
    }

    /// Forget what was heard: modules, links and runs. The places set by hand stay.
    bool clearResults()
    {
        if (modules.empty() && links.empty() && runs.empty())
            return false;
        modules.clear();
        links.clear();
        runs.clear();
        leftOut = false;
        return true;
    }

    /// Forget one module and every link it is part of. Its place on the map goes as well.
    bool forget(uint32_t sn)
    {
        bool changed = false;
        for (size_t i = 0; i < modules.size(); i++)
        {
            if (modules[i].sn == sn)
            {
                modules.erase(modules.begin() + i);
                changed = true;
                break;
            }
        }
        for (size_t i = links.size(); i-- > 0;)
        {
            if (links[i].hearer == sn || links[i].heard == sn)
            {
                links.erase(links.begin() + i);
                changed = true;
            }
        }
        for (size_t i = 0; i < positions.size(); i++)
        {
            if (positions[i].sn == sn)
            {
                positions.erase(positions.begin() + i);
                changed = true;
                break;
            }
        }
        return changed;
    }

private:
    /// Seen so shortly before (by the uptime) that it is the same observation. What was read from
    /// flash has no uptime: the first observation after a start always counts as a new one.
    static bool _recent(uint32_t beforeUp, uint32_t nowUp)
    {
        return beforeUp != 0 && nowUp >= beforeUp && (nowUp - beforeUp) < RADIO_SURVEY_REFRESH_S;
    }

    /// The module of a probe frame: found or added, its time and its run brought up to date
    RadioSurveyModule *_touch(uint32_t sn, RadioSurveyTime when, uint16_t run, uint8_t &result)
    {
        if (!isModule(sn))
            return nullptr;

        RadioSurveyModule *module = find(sn);
        if (module == nullptr)
        {
            if (modules.size() >= RADIO_SURVEY_MAX_MODULES)
            {
                leftOut = true;
                return nullptr;
            }
            RadioSurveyModule added;
            added.sn = sn;
            added.seen = when.now;
            added.seenUp = when.uptime;
            modules.push_back(added);
            module = &modules.back();
            result |= RADIO_SURVEY_CHANGED;
        }
        else if (!_recent(module->seenUp, when.uptime))
        {
            if (module->seen != when.now)
                result |= RADIO_SURVEY_CHANGED;
            module->seen = when.now;
            module->seenUp = when.uptime;
        }

        if (run != 0 && module->run != run)
        {
            module->run = run;
            result |= RADIO_SURVEY_NEW_IN_RUN;
        }
        return module;
    }
};
