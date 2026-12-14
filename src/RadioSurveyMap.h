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
#include <string>
#include <vector>
#include "GeniusPacket.h"

#define RADIO_SURVEY_MAX_MODULES 128   ///< Radio modules the survey keeps (registered or not)
#define RADIO_SURVEY_MAX_LINKS 2048    ///< "A hears B" entries the survey keeps
#define RADIO_SURVEY_MAX_POSITIONS 160 ///< Places on the map set by hand (modules and the gateway)
#define RADIO_SURVEY_MAX_RUNS 32       ///< Alarm lines whose last guided line test is remembered

/// What is heard again within this time is the same observation: its time is not moved and
/// nothing is written to flash for it. The modules repeat their probes for a minute or so, and
/// a frame is passed on by several modules within seconds.
#define RADIO_SURVEY_REFRESH_S 120

/// The time of an observation: the clock for the user, the uptime to tell observations apart
struct RadioSurveyTime
{
    uint32_t now = 0;    ///< Epoch seconds, 0 without a valid clock
    uint32_t uptime = 0; ///< Seconds since the start of the gateway (never 0 for an observation)
};

#define RADIO_SURVEY_CHANGED 0x01    ///< Result bit: something worth writing to flash changed
#define RADIO_SURVEY_NEW_IN_RUN 0x02 ///< Result bit: first time in the guided run that is under way

/* What a link is known from. A probe round asks every module of a line; the other two sources say
 * something about one pair only, whenever such a frame happens to be on the air. */
#define RADIO_SURVEY_BY_PROBE 0x01   ///< The hearer answered a probe request of the other module
#define RADIO_SURVEY_BY_FORWARD 0x02 ///< The hearer passed a frame on that it received from the other module itself
#define RADIO_SURVEY_BY_PRESENT 0x04 ///< The hearer answered a "module missing" report: it hears the named module
#define RADIO_SURVEY_BY_ANY (RADIO_SURVEY_BY_PROBE | RADIO_SURVEY_BY_FORWARD | RADIO_SURVEY_BY_PRESENT)

/// A radio module that took part in a probe - registered in the gateway or not
struct RadioSurveyModule
{
    uint32_t sn = 0;          ///< Serial of the radio module
    uint32_t lineId = 0;      ///< Its alarm line as it named it itself (0: not known)
    uint8_t lineCode = 0;     ///< Its line setting (rotary position), valid with hasLineCode
    bool hasLineCode = false; ///< The module told its line setting
    int8_t rssi = 0;          ///< How well the gateway heard it directly, in dBm (0: never)
    uint32_t rssiTime = 0;    ///< When that was measured (epoch seconds, 0: clock was not set)
    int8_t gwRssi = 0;        ///< How well it heard the Signal Probe of this gateway, in dBm, as its answer told (0: never)
    uint32_t gwRssiTime = 0;  ///< When it told that (epoch seconds, 0: clock was not set)
    uint32_t gwRssiUp = 0;    ///< Uptime of that answer (not stored)
    uint32_t seen = 0;        ///< The last frame that told about it (epoch seconds, 0: clock was not set, or no such frame)
    uint8_t asked = 0;        ///< Probe requests it sent in the last guided run of its line (0: not heard asking)
    uint16_t run = 0;         ///< Guided run it was last heard in (not stored)
    uint32_t seenUp = 0;      ///< Uptime of its last probe frame (not stored)
    uint32_t rssiUp = 0;      ///< Uptime of the signal measurement (not stored)
    uint16_t rssiRun = 0;     ///< Guided run the gateway last heard it directly in (not stored)
    uint16_t askedRun = 0;    ///< Guided run `asked` counts (not stored)
    uint8_t askedSeq = 0;     ///< Sequence number of the request counted last (not stored)
};

/// "hearer hears heard" - or, with `missing`, "hearer reported heard as missing"
struct RadioSurveyLink
{
    uint32_t hearer = 0;      ///< Serial of the module that hears
    uint32_t heard = 0;       ///< Serial of the module it hears
    uint32_t seen = 0;        ///< When it was last confirmed (epoch seconds, 0: clock was not set)
    uint8_t how = 0;          ///< RADIO_SURVEY_BY_* bits: what it is known from (0: only from a "module missing" report)
    bool missing = false;     ///< The hearer reported the other module as missing, and nothing said otherwise since
    uint32_t missingTime = 0; ///< When it reported that (epoch seconds, 0: clock was not set)
    uint16_t run = 0;         ///< Guided run it was last seen in (not stored)
    uint32_t seenUp = 0;      ///< Uptime it was last seen at (not stored)
    uint32_t missingUp = 0;   ///< Uptime of the report (not stored)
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

/// A line test the gateway started and has not ended yet. Kept on flash: after a restart of the
/// gateway the smoke detectors of the line may still be in the test.
struct RadioSurveyOpenTest
{
    uint32_t lineId = 0;  ///< 0: none
    uint8_t lineCode = 0; ///< Line setting the test was sent with
    uint32_t time = 0;    ///< When it was started (epoch seconds, 0: clock was not set)
};

class RadioSurveyMap
{
public:
    std::vector<RadioSurveyModule> modules;
    std::vector<RadioSurveyLink> links;
    std::vector<RadioSurveyPosition> positions;
    std::vector<RadioSurveyRun> runs;
    RadioSurveyOpenTest openTest; ///< A line test of a discovery that has not been ended
    /// The result of the last discovery as JSON, kept on flash until it is put away (empty: none).
    /// Not part of the survey: clearing the survey leaves it.
    std::string result;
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
            if (run != 0)
                module->rssiRun = run;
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
     * @brief A module told in its answer to the Signal Probe of this gateway how well it heard the probe
     *
     * The other direction of gatewayHeard(). A measurement round keeps its best value.
     *
     * @param sn    The module; nothing happens for one the survey does not hold
     * @param level Signal of the probe at the module in dBm; anything but a negative value is none
     * @param when  Time of the answer
     * @return RADIO_SURVEY_* bits
     */
    uint8_t heardGateway(uint32_t sn, int8_t level, RadioSurveyTime when)
    {
        RadioSurveyModule *module = find(sn);
        if (module == nullptr || level >= 0 || level == INT8_MIN)
            return 0;
        uint8_t result = 0;
        const bool sameRound = module->gwRssi != 0 && _recent(module->gwRssiUp, when.uptime);
        if (!sameRound || level > module->gwRssi)
        {
            if (module->gwRssi != level)
                result |= RADIO_SURVEY_CHANGED;
            module->gwRssi = level;
            if (!sameRound)
            {
                if (module->gwRssiTime != when.now)
                    result |= RADIO_SURVEY_CHANGED;
                module->gwRssiTime = when.now;
                module->gwRssiUp = when.uptime;
            }
        }
        return result;
    }

    /**
     * @brief A module hears another one
     *
     * It answered the probe request of the other module, passed a frame on that it received from
     * it, or confirmed in the radio link supervision that it hears it.
     *
     * @param hearer The module that hears
     * @param heard  The module it hears
     * @param when   Time of the frame that says so
     * @param run    Guided run under way, 0: none
     * @param how    RADIO_SURVEY_BY_*: what the frame was
     * @return RADIO_SURVEY_* bits
     */
    uint8_t heard(uint32_t hearer, uint32_t heard, RadioSurveyTime when, uint16_t run = 0,
                  uint8_t how = RADIO_SURVEY_BY_PROBE)
    {
        uint8_t result = 0;
        if (!isModule(hearer) || !isModule(heard) || hearer == heard)
            return result;

        // The module that was heard took part as well, even if the gateway never hears it itself
        if (_touch(hearer, when, run, result) == nullptr || _touch(heard, when, run, result) == nullptr)
            return result;

        for (RadioSurveyLink &link : links)
        {
            if (link.hearer != hearer || link.heard != heard)
                continue;
            if (link.missing)
            {
                // Reported missing, and now heard again: what the link was known from before is history
                link.missing = false;
                link.how = 0;
                link.seenUp = 0;
                result |= RADIO_SURVEY_CHANGED;
            }
            if ((link.how & how) != how)
            {
                link.how |= how;
                result |= RADIO_SURVEY_CHANGED;
            }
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
        link.how = how;
        link.run = run;
        links.push_back(link);
        result |= RADIO_SURVEY_CHANGED;
        if (run != 0)
            result |= RADIO_SURVEY_NEW_IN_RUN;
        return result;
    }

    /**
     * @brief A module reported another one as missing (radio link supervision)
     *
     * The reporter does not hear the other module any more. The link stays in the survey, marked
     * as missing, until a frame says that the reporter hears the module again (heard()).
     * Both modules become part of the survey - the missing one even if nothing was ever heard of it.
     *
     * @param reporter The module that sent the report
     * @param missing  The module it misses
     * @param when     Time of the report
     * @return RADIO_SURVEY_* bits
     */
    uint8_t reportedMissing(uint32_t reporter, uint32_t missing, RadioSurveyTime when)
    {
        uint8_t result = 0;
        if (!isModule(reporter) || !isModule(missing) || reporter == missing)
            return result;
        // The report is a frame of the reporter; of the missing module there is no frame
        if (_touch(reporter, when, 0, result) == nullptr || _add(missing, result) == nullptr)
            return result;

        for (RadioSurveyLink &link : links)
        {
            if (link.hearer != reporter || link.heard != missing)
                continue;
            // The copies of one report, and the reports of one supervision round, are one observation
            if (link.missing && _recent(link.missingUp, when.uptime))
                return result;
            if (!link.missing || link.missingTime != when.now)
                result |= RADIO_SURVEY_CHANGED;
            link.missing = true;
            link.missingTime = when.now;
            link.missingUp = when.uptime;
            link.run = 0;
            return result;
        }

        if (links.size() >= RADIO_SURVEY_MAX_LINKS)
        {
            leftOut = true;
            return result;
        }
        RadioSurveyLink link;
        link.hearer = reporter;
        link.heard = missing;
        link.missing = true;
        link.missingTime = when.now;
        link.missingUp = when.uptime;
        links.push_back(link);
        result |= RADIO_SURVEY_CHANGED;
        return result;
    }

    /**
     * @brief A module of the survey sent a probe request during a guided run
     *
     * A module asks again until it got an answer, so the number of its requests tells how long
     * it went without one. The repetitions of one request share its sequence number and count once.
     *
     * @param sn       The module that asked
     * @param sequence Sequence number of the request
     * @param run      Guided run under way, 0: none (nothing is counted then)
     * @return RADIO_SURVEY_* bits
     */
    uint8_t asked(uint32_t sn, uint8_t sequence, uint16_t run)
    {
        RadioSurveyModule *module = run != 0 ? find(sn) : nullptr;
        if (module == nullptr)
            return 0;
        if (module->askedRun != run)
        {
            module->askedRun = run;
            module->askedSeq = sequence;
            module->asked = 1;
            return RADIO_SURVEY_CHANGED;
        }
        if (module->askedSeq == sequence)
            return 0;
        module->askedSeq = sequence;
        if (module->asked < UINT8_MAX)
            module->asked++;
        return RADIO_SURVEY_CHANGED;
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

    /// Modules of the alarm line seen in the guided run. The others only answered the modules of the
    /// line: they belong to another installation.
    uint16_t lineModulesInRun(uint16_t run, uint32_t lineId) const
    {
        uint16_t count = 0;
        for (const RadioSurveyModule &module : modules)
            count += (module.run == run && module.lineId == lineId);
        return count;
    }

    /// Remember the guided line test of an alarm line that just ended (the oldest goes when full).
    /// `now`: epoch seconds, 0 without a valid clock.
    void noteRun(uint32_t lineId, uint32_t now, uint16_t run)
    {
        // The count of requests is the one of the last run of the line: a module of the line
        // that was not heard asking in this run has none
        for (RadioSurveyModule &module : modules)
            if (module.lineId == lineId && module.askedRun != run)
                module.asked = 0;

        RadioSurveyRun entry;
        entry.lineId = lineId;
        entry.time = now;
        entry.modules = lineModulesInRun(run, lineId);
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

    /**
     * @brief The guided line test of an alarm line ended as planned: it replaces what earlier tests said
     *
     * Only what a line test or a Signal Probe tells is replaced. What the modules showed by passing
     * frames on, and what the radio link supervision reported, stays.
     * - A link of a module of the line that was known from a probe and was not heard again in this
     *   test loses that source; a link known from nothing else goes.
     * - A module of the line that belongs to no smoke detector of the gateway, was heard neither in
     *   this test nor in the Signal Probe before it, and is part of no link any more, goes.
     * - How well the gateway hears a module of the line is forgotten if it did not hear the module
     *   itself, neither in this test nor in the Signal Probe before it - and with it how well the
     *   module heard the gateway.
     *
     * @param lineId     The alarm line
     * @param run        The guided run of its test
     * @param probeRun   The run of the Signal Probe of the same discovery, 0: none
     * @param registered Says whether a module belongs to a smoke detector of the gateway
     * @return true if something changed
     */
    template <typename Registered>
    bool replaceLine(uint32_t lineId, uint16_t run, uint16_t probeRun, Registered registered)
    {
        if (!isLine(lineId) || run == 0)
            return false;
        bool changed = false;
        auto ofLine = [&](uint32_t sn)
        {
            const RadioSurveyModule *module = find(sn);
            return module != nullptr && module->lineId == lineId;
        };
        auto inThisDiscovery = [&](uint16_t seenIn)
        { return seenIn != 0 && (seenIn == run || seenIn == probeRun); };

        for (size_t i = links.size(); i-- > 0;)
        {
            RadioSurveyLink &link = links[i];
            if (link.missing || link.run == run || !(link.how & RADIO_SURVEY_BY_PROBE))
                continue;
            if (!ofLine(link.hearer) && !ofLine(link.heard))
                continue;
            link.how &= (uint8_t)~RADIO_SURVEY_BY_PROBE;
            if (link.how == 0)
                links.erase(links.begin() + i);
            changed = true;
        }

        for (size_t i = modules.size(); i-- > 0;)
        {
            RadioSurveyModule &module = modules[i];
            if (module.lineId != lineId)
                continue;
            if ((module.rssi != 0 || module.gwRssi != 0) && !inThisDiscovery(module.rssiRun))
            {
                module.rssi = 0;
                module.rssiTime = 0;
                module.rssiUp = 0;
                module.gwRssi = 0;
                module.gwRssiTime = 0;
                module.gwRssiUp = 0;
                changed = true;
            }
            if (inThisDiscovery(module.run) || registered(module.sn))
                continue;
            bool linked = false;
            for (const RadioSurveyLink &link : links)
                linked = linked || link.hearer == module.sn || link.heard == module.sn;
            if (!linked)
                changed |= _drop(module.sn); // the run of the line stays: it is the test that just ended
        }
        return changed;
    }

    /// Whether the module (or the gateway) has a place on the map
    bool hasPosition(uint32_t sn) const
    {
        for (const RadioSurveyPosition &position : positions)
            if (position.sn == sn)
                return true;
        return false;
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

    /// Forget one module and every link it is part of. Its place on the map goes as well. With the last
    /// module of an alarm line the line test of that line goes: nothing it found is left.
    bool forget(uint32_t sn)
    {
        const RadioSurveyModule *module = find(sn);
        const uint32_t lineId = module != nullptr ? module->lineId : 0;
        bool changed = _drop(sn);
        if (!isLine(lineId))
            return changed;
        for (const RadioSurveyModule &other : modules)
            if (other.lineId == lineId)
                return changed;
        for (size_t i = 0; i < runs.size(); i++)
        {
            if (runs[i].lineId == lineId)
            {
                runs.erase(runs.begin() + i);
                changed = true;
                break;
            }
        }
        return changed;
    }

private:
    /// Take one module out: the module, every link it is part of and its place on the map
    bool _drop(uint32_t sn)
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

    /// Seen so shortly before (by the uptime) that it is the same observation. What was read from
    /// flash has no uptime: the first observation after a start always counts as a new one.
    static bool _recent(uint32_t beforeUp, uint32_t nowUp)
    {
        return beforeUp != 0 && nowUp >= beforeUp && (nowUp - beforeUp) < RADIO_SURVEY_REFRESH_S;
    }

    /// A module the survey has to hold although no frame of it was received: found or added
    RadioSurveyModule *_add(uint32_t sn, uint8_t &result)
    {
        if (!isModule(sn))
            return nullptr;
        RadioSurveyModule *module = find(sn);
        if (module != nullptr)
            return module;
        if (modules.size() >= RADIO_SURVEY_MAX_MODULES)
        {
            leftOut = true;
            return nullptr;
        }
        RadioSurveyModule added;
        added.sn = sn;
        modules.push_back(added);
        result |= RADIO_SURVEY_CHANGED;
        return &modules.back();
    }

    /// The module a frame tells about: found or added, its time and its run brought up to date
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
