// Host-side unit tests for src/RadioSurveyMap.h (who hears whom, and how well the gateway hears them).
// Build and run: tests/native/run.ps1, or with g++:
//   g++ -std=c++17 -Wall -Wextra -I src tests/native/test_survey.cpp -o test_survey && ./test_survey
//
// All serial numbers and alarm line IDs are made up.

#include <RadioSurveyMap.h>

#include <cstdio>

static int g_checks = 0, g_failed = 0;
#define CHECK(cond)                                                                   \
    do                                                                                \
    {                                                                                 \
        g_checks++;                                                                   \
        if (!(cond))                                                                  \
        {                                                                             \
            g_failed++;                                                               \
            std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond);               \
        }                                                                             \
    } while (0)

static const uint32_t A = 70900301u, B = 70900302u, C = 70900303u;
static const uint32_t LINE = 0x7E57A1A0u;
static const uint32_t T0 = 1797000000u; // a valid clock

static RadioSurveyTime at(uint32_t seconds, bool clock = true)
{
    RadioSurveyTime when;
    when.uptime = 100 + seconds;
    when.now = clock ? T0 + seconds : 0;
    return when;
}

static void test_links_have_a_direction()
{
    RadioSurveyMap map;
    CHECK(map.heard(A, B, at(0)) == RADIO_SURVEY_CHANGED); // A answered B's request: A hears B
    CHECK(map.links.size() == 1 && map.links[0].hearer == A && map.links[0].heard == B);
    CHECK(map.modules.size() == 2); // the module that asked is part of the survey as well
    CHECK(map.heard(B, A, at(1)) == RADIO_SURVEY_CHANGED); // the other direction is a link of its own
    CHECK(map.links.size() == 2);
}

static void test_repeats_are_one_observation()
{
    RadioSurveyMap map;
    map.heard(A, B, at(0));
    CHECK(map.heard(A, B, at(30)) == 0); // repeated within the same test: nothing to write
    CHECK(map.links[0].seen == T0);
    CHECK(map.heard(A, B, at(RADIO_SURVEY_REFRESH_S + 5)) == RADIO_SURVEY_CHANGED); // a later test
    CHECK(map.links[0].seen == T0 + RADIO_SURVEY_REFRESH_S + 5);
    CHECK(map.links.size() == 1);
}

static void test_what_is_no_module()
{
    RadioSurveyMap map;
    CHECK(map.heard(A, A, at(0)) == 0);
    CHECK(map.heard(A, 0, at(0)) == 0);
    CHECK(map.heard(0xFFFFFFFFu, A, at(0)) == 0);
    CHECK(map.heard(GATEWAY_ID, A, at(0)) == 0); // a gateway is no radio module of the line
    CHECK(map.gatewayHeard(GATEWAY_ID, -60, at(0)) == 0);
    CHECK(map.modules.empty() && map.links.empty());
}

static void test_signal_of_the_gateway()
{
    RadioSurveyMap map;
    CHECK(map.gatewayHeard(A, -72, at(0), 0x13) == RADIO_SURVEY_CHANGED);
    RadioSurveyModule *module = map.find(A);
    CHECK(module != nullptr && module->rssi == -72 && module->rssiTime == T0);
    CHECK(module->hasLineCode && module->lineCode == 0x13);

    CHECK(map.gatewayHeard(A, -80, at(2), 0x13) == 0); // the same round keeps its best value
    CHECK(map.find(A)->rssi == -72);
    CHECK(map.gatewayHeard(A, -65, at(4), 0x13) == RADIO_SURVEY_CHANGED);
    CHECK(map.find(A)->rssi == -65 && map.find(A)->rssiTime == T0);

    // A later round replaces the value, also by a worse one
    CHECK(map.gatewayHeard(A, -84, at(RADIO_SURVEY_REFRESH_S + 10), 0x13) == RADIO_SURVEY_CHANGED);
    CHECK(map.find(A)->rssi == -84 && map.find(A)->rssiTime == T0 + RADIO_SURVEY_REFRESH_S + 10);

    // The line setting can change (the module was set to another line)
    CHECK(map.gatewayHeard(A, -84, at(RADIO_SURVEY_REFRESH_S + 11), 0x21) == RADIO_SURVEY_CHANGED);
    CHECK(map.find(A)->lineCode == 0x21);
}

static void test_signal_at_the_module()
{
    RadioSurveyMap map;
    CHECK(map.heardGateway(A, -60, at(0)) == 0); // not part of the survey: not added
    CHECK(map.modules.empty());
    map.gatewayHeard(A, -66, at(0));
    CHECK(map.heardGateway(A, 0, at(0)) == 0);        // not told
    CHECK(map.heardGateway(A, 12, at(0)) == 0);       // no level
    CHECK(map.heardGateway(A, INT8_MIN, at(0)) == 0); // no level either
    CHECK(map.find(A)->gwRssi == 0);

    CHECK(map.heardGateway(A, -61, at(1)) == RADIO_SURVEY_CHANGED);
    CHECK(map.find(A)->gwRssi == -61 && map.find(A)->gwRssiTime == T0 + 1);
    CHECK(map.heardGateway(A, -70, at(3)) == 0); // the same round keeps its best value
    CHECK(map.heardGateway(A, -58, at(5)) == RADIO_SURVEY_CHANGED);
    CHECK(map.find(A)->gwRssi == -58 && map.find(A)->gwRssiTime == T0 + 1);
    // A later round replaces the value, also by a worse one
    CHECK(map.heardGateway(A, -77, at(RADIO_SURVEY_REFRESH_S + 10)) == RADIO_SURVEY_CHANGED);
    CHECK(map.find(A)->gwRssi == -77 && map.find(A)->gwRssiTime == T0 + RADIO_SURVEY_REFRESH_S + 10);
    CHECK(map.find(A)->rssi == -66); // the other direction stays
}

static void test_without_a_clock()
{
    RadioSurveyMap map;
    CHECK(map.heard(A, B, at(0, false)) == RADIO_SURVEY_CHANGED);
    CHECK(map.links[0].seen == 0);
    CHECK(map.heard(A, B, at(30, false)) == 0);
    CHECK(map.heard(A, B, at(600, false)) == 0); // heard again, but there is no time to keep
    // With the clock set, the time is taken
    CHECK(map.heard(A, B, at(1200)) == RADIO_SURVEY_CHANGED);
    CHECK(map.links[0].seen == T0 + 1200);
    // A link read from flash has no uptime: the first observation after a start is a new one
    map.links[0].seenUp = 0;
    CHECK(map.heard(A, B, at(1201)) == RADIO_SURVEY_CHANGED);
}

static void test_guided_run()
{
    RadioSurveyMap map;
    map.heard(A, B, at(0)); // before the run
    const uint16_t run = 7;
    CHECK(map.heard(A, B, at(10), run) == RADIO_SURVEY_NEW_IN_RUN); // known link, first time in this run
    CHECK(map.heard(A, B, at(11), run) == 0);
    CHECK(map.heard(C, A, at(12), run) == (RADIO_SURVEY_CHANGED | RADIO_SURVEY_NEW_IN_RUN));
    CHECK(map.gatewayHeard(C, -70, at(12), -1, run) == RADIO_SURVEY_CHANGED);
    CHECK(map.linksInRun(run) == 2);
    CHECK(map.modulesInRun(run) == 3);

    // Of the line are only the modules known to be: B answered, but belongs to another installation
    map.learnLine(A, LINE);
    map.learnLine(C, LINE);
    map.learnLine(B, LINE + 1);
    CHECK(map.lineModulesInRun(run, LINE) == 2);
    CHECK(map.lineModulesInRun(run, LINE + 1) == 1);
    CHECK(map.lineModulesInRun(run + 1, LINE) == 0);

    map.noteRun(LINE, T0 + 100, run);
    CHECK(map.runs.size() == 1 && map.runs[0].lineId == LINE && map.runs[0].links == 2 && map.runs[0].modules == 2);
    map.noteRun(LINE, T0 + 900, run); // a second run of the line replaces the first
    CHECK(map.runs.size() == 1 && map.runs[0].time == T0 + 900);
    for (uint32_t i = 1; i <= RADIO_SURVEY_MAX_RUNS; i++)
        map.noteRun(LINE + i, T0 + 1000 + i, run);
    CHECK(map.runs.size() == RADIO_SURVEY_MAX_RUNS);
    CHECK(map.runs.front().lineId == LINE + 1); // the oldest went
}

static void test_line_of_a_module()
{
    RadioSurveyMap map;
    CHECK(!map.learnLine(A, LINE)); // not part of the survey: not added
    CHECK(map.modules.empty());
    map.gatewayHeard(A, -70, at(0));
    CHECK(!map.learnLine(A, 0xFFFFFFFFu)); // "every line" names no line
    CHECK(map.learnLine(A, LINE));
    CHECK(!map.learnLine(A, LINE));
    CHECK(map.find(A)->lineId == LINE);
}

static void test_positions()
{
    RadioSurveyMap map;
    CHECK(map.setPosition(A, 120, -40));
    CHECK(!map.setPosition(A, 120, -40));
    CHECK(map.setPosition(A, 121, -40));
    CHECK(map.setPosition(GATEWAY_ID, 0, 0)); // the gateway has a place on the map as well
    CHECK(!map.setPosition(0, 1, 1));
    CHECK(map.positions.size() == 2);

    map.heard(A, B, at(0));
    CHECK(map.clearResults());
    CHECK(map.modules.empty() && map.links.empty());
    CHECK(map.positions.size() == 2); // the places stay
    CHECK(!map.clearResults());
    CHECK(map.clearPositions());
    CHECK(!map.clearPositions());
}

static void test_positions_full()
{
    RadioSurveyMap map;
    for (uint32_t i = 0; i < RADIO_SURVEY_MAX_POSITIONS; i++)
        CHECK(map.setPosition(1000 + i, (int16_t)i, 0));
    CHECK(map.positions.size() == RADIO_SURVEY_MAX_POSITIONS);
    CHECK(!map.setPosition(1000, 0, 0)); // there already and not moved: nothing to do
    CHECK(map.hasPosition(1000) && !map.leftOut);
    CHECK(map.setPosition(1000, 1, 0)); // there already: it moves
    CHECK(!map.setPosition(5000, 1, 1)); // no room for another one
    CHECK(!map.hasPosition(5000) && map.leftOut);
}

static void test_forget()
{
    RadioSurveyMap map;
    map.heard(A, B, at(0));
    map.heard(B, A, at(0));
    map.heard(C, B, at(0));
    map.setPosition(A, 5, 5);
    CHECK(map.forget(A));
    CHECK(map.find(A) == nullptr && map.modules.size() == 2);
    CHECK(map.links.size() == 1 && map.links[0].hearer == C);
    CHECK(map.positions.empty());
    CHECK(!map.forget(A));
}

static void test_forgetting_the_last_module_of_a_line_takes_its_line_test()
{
    RadioSurveyMap map;
    const uint16_t run = 3;
    map.gatewayHeard(A, -70, at(0), -1, run);
    map.gatewayHeard(B, -72, at(0), -1, run);
    map.gatewayHeard(C, -74, at(0), -1, run);
    map.learnLine(A, LINE);
    map.learnLine(B, LINE);
    map.learnLine(C, LINE + 1);
    map.noteRun(LINE, T0, run);
    map.noteRun(LINE + 1, T0, run);
    map.noteRun(LINE + 2, T0, run); // a line test that heard no module
    CHECK(map.runs.size() == 3);

    CHECK(map.forget(A));
    CHECK(map.runs.size() == 3); // B is still of the line
    CHECK(map.forget(B));
    CHECK(map.runs.size() == 2 && map.runs[0].lineId == LINE + 1 && map.runs[1].lineId == LINE + 2);
    CHECK(!map.forget(B));
    CHECK(map.runs.size() == 2);

    // A module that named no line takes no line test with it
    const uint32_t noLine = 70900304u;
    map.gatewayHeard(noLine, -70, at(0), -1, run);
    CHECK(map.forget(noLine));
    CHECK(map.runs.size() == 2);

    // A line test that ends without one of the modules heard before keeps its own entry
    RadioSurveyMap again;
    again.gatewayHeard(A, -70, at(0), -1, 1);
    again.learnLine(A, LINE);
    again.noteRun(LINE, T0, 2);
    CHECK(again.replaceLine(LINE, 2, 0, [](uint32_t) { return false; }));
    CHECK(again.modules.empty());
    CHECK(again.runs.size() == 1 && again.runs[0].lineId == LINE && again.runs[0].modules == 0);
}

static void test_what_a_link_is_known_from()
{
    RadioSurveyMap map;
    // B passed a frame of A on that it had from A itself: B hears A
    CHECK(map.heard(B, A, at(0), 0, RADIO_SURVEY_BY_FORWARD) == RADIO_SURVEY_CHANGED);
    CHECK(map.links.size() == 1 && map.links[0].how == RADIO_SURVEY_BY_FORWARD);
    CHECK(map.heard(B, A, at(5), 0, RADIO_SURVEY_BY_FORWARD) == 0); // the copies of other frames in the same minutes
    // A probe round confirms it: both sources are kept
    CHECK(map.heard(B, A, at(10)) == RADIO_SURVEY_CHANGED);
    CHECK(map.links[0].how == (RADIO_SURVEY_BY_PROBE | RADIO_SURVEY_BY_FORWARD));
    CHECK(map.heard(B, A, at(11)) == 0);
    // A "present" answer of the radio link supervision
    CHECK(map.heard(C, A, at(12), 0, RADIO_SURVEY_BY_PRESENT) == RADIO_SURVEY_CHANGED);
    CHECK(map.links.size() == 2 && map.links[1].how == RADIO_SURVEY_BY_PRESENT);
    // A link known already is kept fresh by any source
    CHECK(map.heard(B, A, at(RADIO_SURVEY_REFRESH_S + 20), 0, RADIO_SURVEY_BY_FORWARD) == RADIO_SURVEY_CHANGED);
    CHECK(map.links[0].seen == T0 + RADIO_SURVEY_REFRESH_S + 20);
}

static void test_reported_missing()
{
    RadioSurveyMap map;
    map.heard(A, B, at(0));
    map.heard(B, A, at(0));

    // A reports B as missing: that direction is marked, the other one is left alone
    CHECK(map.reportedMissing(A, B, at(100)) == RADIO_SURVEY_CHANGED);
    CHECK(map.links.size() == 2);
    CHECK(map.links[0].missing && map.links[0].missingTime == T0 + 100);
    CHECK(!map.links[1].missing);
    CHECK(map.reportedMissing(A, B, at(101)) == 0); // the copies of the report
    // The report of a later supervision round moves the time
    CHECK(map.reportedMissing(A, B, at(100 + 4 * 3600)) == RADIO_SURVEY_CHANGED);
    CHECK(map.links[0].missingTime == T0 + 100 + 4 * 3600);

    // A module nothing was ever heard of becomes part of the survey with the report
    CHECK(map.reportedMissing(A, C, at(200)) == RADIO_SURVEY_CHANGED);
    CHECK(map.find(C) != nullptr && map.find(C)->seen == 0);
    CHECK(map.links.size() == 3 && map.links[2].missing && map.links[2].how == 0);

    // Heard again: the mark goes, and the link is known from what said so
    CHECK(map.heard(A, B, at(100 + 5 * 3600), 0, RADIO_SURVEY_BY_FORWARD) == RADIO_SURVEY_CHANGED);
    CHECK(!map.links[0].missing && map.links[0].how == RADIO_SURVEY_BY_FORWARD);
    CHECK(map.links[0].seen == T0 + 100 + 5 * 3600);
    CHECK(map.heard(A, C, at(100 + 5 * 3600)) == RADIO_SURVEY_CHANGED);
    CHECK(!map.links[2].missing && map.links[2].how == RADIO_SURVEY_BY_PROBE);

    // No report about itself, a gateway or "all modules"
    CHECK(map.reportedMissing(A, A, at(300)) == 0);
    CHECK(map.reportedMissing(A, GATEWAY_ID, at(300)) == 0);
    CHECK(map.reportedMissing(0xFFFFFFFFu, A, at(300)) == 0);
    CHECK(map.links.size() == 3);

    // A missing link is no link of a guided run
    const uint16_t run = 3;
    map.heard(B, A, at(6 * 3600), run);
    map.reportedMissing(B, A, at(6 * 3600 + 5));
    CHECK(map.linksInRun(run) == 0);
}

static void test_requests_are_counted()
{
    RadioSurveyMap map;
    const uint16_t run = 4;
    CHECK(map.asked(A, 0x10, run) == 0); // not part of the survey: its frame was not heard directly
    map.gatewayHeard(A, -70, at(0), -1, run);
    CHECK(map.asked(A, 0x10, 0) == 0); // outside a guided run nothing is counted
    CHECK(map.find(A)->asked == 0);

    CHECK(map.asked(A, 0x10, run) == RADIO_SURVEY_CHANGED);
    CHECK(map.asked(A, 0x10, run) == 0); // the repetitions of the request
    CHECK(map.asked(A, 0x10, run) == 0);
    CHECK(map.find(A)->asked == 1);
    CHECK(map.asked(A, 0x13, run) == RADIO_SURVEY_CHANGED); // it asked again: no answer so far
    CHECK(map.asked(A, 0x13, run) == 0);
    CHECK(map.asked(A, 0x14, run) == RADIO_SURVEY_CHANGED);
    CHECK(map.find(A)->asked == 3);

    // The next run starts at one, even with the same sequence number
    CHECK(map.asked(A, 0x14, run + 1) == RADIO_SURVEY_CHANGED);
    CHECK(map.find(A)->asked == 1);

    // The count is the one of the last run of the line: not heard asking in it means none
    map.gatewayHeard(B, -70, at(0), -1, run);
    map.asked(B, 0x01, run);
    map.find(A)->lineId = LINE;
    map.find(B)->lineId = LINE;
    map.gatewayHeard(C, -70, at(0), -1, run);
    map.asked(C, 0x01, run);
    map.find(C)->lineId = LINE + 1; // a module of another line keeps its count
    map.noteRun(LINE, T0 + 100, run + 1);
    CHECK(map.find(A)->asked == 1 && map.find(B)->asked == 0 && map.find(C)->asked == 1);

    // It does not run over
    for (int i = 0; i < 300; i++)
        map.asked(A, (uint8_t)i, run + 2);
    CHECK(map.find(A)->asked == 255);
}

static void test_limits()
{
    RadioSurveyMap map;
    for (uint32_t i = 0; i < RADIO_SURVEY_MAX_MODULES + 10; i++)
        map.gatewayHeard(71000000u + i, -70, at(0));
    CHECK(map.modules.size() == RADIO_SURVEY_MAX_MODULES);
    CHECK(map.leftOut);
    CHECK(map.heard(71000000u, 72000000u, at(0)) == 0); // no room for the module that asked
    CHECK(map.links.empty());

    RadioSurveyMap full;
    for (uint32_t a = 0; a < 60 && full.links.size() < RADIO_SURVEY_MAX_LINKS; a++)
        for (uint32_t b = 0; b < 60; b++)
            full.heard(71000000u + a, 71000000u + b, at(0));
    CHECK(full.links.size() == RADIO_SURVEY_MAX_LINKS);
    CHECK(full.leftOut);
}

static void test_a_line_test_replaces_the_earlier_one()
{
    const uint32_t D = 70900304u, F = 70900306u, G = 70900307u, OTHER = LINE + 7;
    RadioSurveyMap map;
    // An earlier test of the line (run 1)
    map.heard(A, B, at(0), 1);
    map.heard(B, A, at(1), 1);
    map.heard(C, A, at(2), 1);
    map.heard(A, C, at(3), 1);
    map.heard(A, C, at(4), 0, RADIO_SURVEY_BY_FORWARD); // A passed a frame of C on as well
    map.heard(F, A, at(5), 1);
    map.gatewayHeard(A, -70, at(6), -1, 1);
    map.gatewayHeard(B, -75, at(6), -1, 1);
    map.gatewayHeard(C, -85, at(6), -1, 1);
    map.heardGateway(C, -80, at(6));
    map.reportedMissing(G, A, at(7)); // supervision
    map.heard(D, 70900399u, at(8), 1); // a module of another line
    for (uint32_t sn : {A, B, C, F, G})
        map.learnLine(sn, LINE);
    map.learnLine(D, OTHER);
    map.setPosition(F, 10, 20);
    CHECK(map.links.size() == 7);
    auto registered = [&](uint32_t sn)
    { return sn == A || sn == B; };

    CHECK(!map.replaceLine(LINE, 0, 0, registered)); // no run: nothing to replace with

    // The discovery: A answers its Signal Probe (run 5), the line test (run 6) hears B hear A
    map.gatewayHeard(A, -68, at(1000), -1, 5);
    map.heardGateway(A, -62, at(1000));
    map.heard(B, A, at(1100), 6);
    map.gatewayHeard(B, -74, at(1100), -1, 6);

    CHECK(map.replaceLine(LINE, 6, 5, registered));
    auto link = [&](uint32_t hearer, uint32_t heard) -> const RadioSurveyLink *
    {
        for (const RadioSurveyLink &l : map.links)
            if (l.hearer == hearer && l.heard == heard)
                return &l;
        return nullptr;
    };
    CHECK(link(A, B) == nullptr);                                 // known from the earlier test only
    CHECK(link(B, A) != nullptr && link(B, A)->how == RADIO_SURVEY_BY_PROBE); // heard again
    CHECK(link(C, A) == nullptr);
    CHECK(link(A, C) != nullptr && link(A, C)->how == RADIO_SURVEY_BY_FORWARD); // the passed-on frame stays
    CHECK(link(G, A) != nullptr && link(G, A)->missing);          // the supervision report stays
    CHECK(link(D, 70900399u) != nullptr);                         // another line is not touched
    CHECK(map.find(F) == nullptr);                                // unknown, not heard, no link left
    for (const RadioSurveyPosition &position : map.positions)
        CHECK(position.sn != F);
    CHECK(map.find(C) != nullptr && map.find(C)->rssi == 0);      // still linked, but not heard by the gateway now
    CHECK(map.find(C)->gwRssi == 0 && map.find(C)->gwRssiTime == 0); // and what it said about the gateway goes with it
    CHECK(map.find(A)->gwRssi == -62);                            // told in this discovery
    CHECK(map.find(G) != nullptr);                                // reported missing: part of a link
    CHECK(map.find(A)->rssi == -68 && map.find(B)->rssi == -74);  // heard in this discovery
    CHECK(!map.replaceLine(LINE, 6, 5, registered));              // nothing left to replace

    // A registered smoke detector stays in the survey, heard or not
    map.heard(70900308u, A, at(2000), 7);
    map.learnLine(70900308u, LINE);
    map.replaceLine(LINE, 8, 0, [](uint32_t sn)
                    { return sn == 70900308u; });
    CHECK(map.find(70900308u) != nullptr);
}

static void test_open_line_test()
{
    RadioSurveyMap map;
    CHECK(map.openTest.lineId == 0);
    map.openTest.lineId = LINE;
    map.openTest.lineCode = 0x13;
    map.gatewayHeard(A, -70, at(0));
    CHECK(map.clearResults());
    CHECK(map.openTest.lineId == LINE); // forgetting what was heard leaves the test that is on
}

int main()
{
    test_links_have_a_direction();
    test_repeats_are_one_observation();
    test_what_is_no_module();
    test_signal_of_the_gateway();
    test_signal_at_the_module();
    test_without_a_clock();
    test_guided_run();
    test_line_of_a_module();
    test_positions();
    test_positions_full();
    test_forget();
    test_forgetting_the_last_module_of_a_line_takes_its_line_test();
    test_what_a_link_is_known_from();
    test_reported_missing();
    test_requests_are_counted();
    test_limits();
    test_a_line_test_replaces_the_earlier_one();
    test_open_line_test();
    std::printf("%d checks, %d failed\n", g_checks, g_failed);
    return g_failed ? 1 : 0;
}
