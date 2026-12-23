// Host-side unit tests for src/GeniusPacket.cpp (classification of received frames).
// Build and run: tests/native/run.ps1, or with g++:
//   g++ -std=c++17 -Wall -Wextra -I src tests/native/test_packets.cpp src/GeniusPacket.cpp -o test_packets && ./test_packets
//
// The frames are those of line and network tests on a line of old FM Basis, old FM Pro and FM Pro X modules set
// to A.1 (issue #33) - header, flags, family, type and payload as captured; serial numbers and alarm line ID
// replaced by made-up ones.

#include <GeniusPacket.h>

#include <cstdio>
#include <vector>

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

static const uint32_t LINE = 0x7E57A1A0u;   // made-up alarm line
static const uint32_t OLD_PRO = 70900201u;  // the old FM Pro the test was started on
static const uint32_t OLD_BASIS = 70900202u; // an old FM Basis that forwards
static const uint8_t A1 = 0x01;              // line code of the rotary position A.1

static void put32(std::vector<uint8_t> &f, uint32_t v)
{
    f.push_back(uint8_t(v >> 24));
    f.push_back(uint8_t(v >> 16));
    f.push_back(uint8_t(v >> 8));
    f.push_back(uint8_t(v));
}

/// Common part of a frame (offsets 0 - 25) followed by the message body (family, type, payload).
static std::vector<uint8_t> frame(uint16_t remTx, uint8_t code, uint32_t origin, uint32_t sender, uint32_t line,
                                  uint8_t hops, uint8_t seq, uint8_t flags, std::vector<uint8_t> body)
{
    std::vector<uint8_t> f = {0x02, uint8_t(remTx >> 8), uint8_t(remTx), code, 0xFF, 0xFF, 0xFF, 0xFF, code};
    put32(f, origin);
    f.push_back(code);
    put32(f, sender);
    put32(f, line);
    f.push_back(hops);
    f.push_back(seq);
    f.push_back(flags);
    f.push_back(0x00);
    f.insert(f.end(), body.begin(), body.end());
    return f;
}

static genius_packet_t analyze(const std::vector<uint8_t> &f)
{
    genius_packet_t p;
    CHECK(genius_analyze_packet(f.data(), f.size(), &p));
    return p;
}

static void test_network_test_of_an_old_fm_pro()
{
    // Start: test mode 0x06. Only a network test carries the collective bit (flags 0x58 instead of 0x48), and only
    // with DIP 3 (send collective alarm) of this module on - an old FM Basis, without DIP switches, sends 0x48.
    auto start = frame(0xCC18, A1, OLD_PRO, OLD_PRO, LINE, 0x0F, 0x15, 0x58, {0x66, 0x04, 0x06});
    CHECK(start.size() == 29);
    genius_packet_t p = analyze(start);
    CHECK(p.type == HPT_NETWORK_TEST_START);
    CHECK(p.origin_id == OLD_PRO && p.sender_id == OLD_PRO);
    CHECK(p.line_id == LINE);
    CHECK(p.origin_line_code == A1);
    CHECK(p.hops == 0); // hops travelled: the original
    CHECK(p.sequence == 0x15 && p.sender_line_code == A1);

    // The copy an old FM Basis forwarded: its own serial as sender, the originator's line code stays
    auto copy = frame(0xCC18, A1, OLD_PRO, OLD_BASIS, LINE, 0x0E, 0x15, 0x58, {0x66, 0x04, 0x06});
    p = analyze(copy);
    CHECK(p.type == HPT_NETWORK_TEST_START);
    CHECK(p.origin_id == OLD_PRO && p.sender_id == OLD_BASIS);
    CHECK(p.origin_line_code == A1);
    CHECK(p.hops == 1); // forwarded once
    CHECK(p.sequence == 0x15); // the copy keeps the sequence number of the original

    // Stop: test mode 0x00, also with the collective bit
    p = analyze(frame(0xCC18, A1, OLD_PRO, OLD_PRO, LINE, 0x0F, 0x20, 0x58, {0x66, 0x04, 0x00}));
    CHECK(p.type == HPT_LINE_TEST_STOP);
    CHECK(p.origin_line_code == A1);
}

static void test_line_test_frames()
{
    // Stop of a line test from an old FM Basis, forwarded once (flags 0x48)
    genius_packet_t p = analyze(frame(0xCC18, A1, OLD_BASIS, OLD_PRO, LINE, 0x0E, 0x34, 0x48, {0x66, 0x04, 0x00}));
    CHECK(p.type == HPT_LINE_TEST_STOP);
    CHECK(p.origin_id == OLD_BASIS && p.origin_line_code == A1);

    p = analyze(frame(0xCC18, 0x00, OLD_BASIS, OLD_BASIS, LINE, 0x0F, 0x5B, 0x48, {0x66, 0x04, 0x04}));
    CHECK(p.type == HPT_LINE_TEST_START);

    // A test mode that is not known stays unclassified
    p = analyze(frame(0xCC18, A1, OLD_BASIS, OLD_BASIS, LINE, 0x0F, 0x5C, 0x48, {0x66, 0x04, 0x05}));
    CHECK(p.type == HPT_UNKNOWN);
}

static void test_mount_event()
{
    // Sent by an old FM Pro when its detector is taken off its base (01) and put back (00), with or without a test
    // started off the base. Family 0x33 is the radio link supervision; type 0x04 must not be taken for one of its
    // known telegrams.
    auto off = frame(0xCC18, A1, OLD_PRO, OLD_PRO, LINE, 0x0F, 0x14, 0x41, {0x33, 0x04, 0x01});
    auto on = frame(0x01AB, A1, OLD_PRO, OLD_PRO, LINE, 0x0F, 0x21, 0x20, {0x33, 0x04, 0x00});
    CHECK(off.size() == 29 && on.size() == 29);
    genius_packet_t p = analyze(off);
    CHECK(p.type == HPT_MOUNT_EVENT);
    CHECK(p.mount_event == GENIUS_MOUNT_EVENT_DISMOUNTED);
    p = analyze(on);
    CHECK(p.type == HPT_MOUNT_EVENT);
    CHECK(p.mount_event == GENIUS_MOUNT_EVENT_MOUNTED);
    for (const auto &f : {off, on})
    {
        p = analyze(f);
        // the common part names the module and its line, so the alarm line can be learned from it
        CHECK(p.origin_id == OLD_PRO && p.sender_id == OLD_PRO);
        CHECK(p.line_id == LINE);
        CHECK(p.origin_line_code == A1);
        CHECK(p.hops == 0);
    }

    // "Removed" is known, though not seen on air yet
    p = analyze(frame(0xCC18, A1, OLD_PRO, OLD_PRO, LINE, 0x0F, 0x15, 0x41, {0x33, 0x04, 0x02}));
    CHECK(p.type == HPT_MOUNT_EVENT);
    CHECK(p.mount_event == GENIUS_MOUNT_EVENT_REMOVED);

    // An event byte that is not known, or another length, stays unclassified
    p = analyze(frame(0xCC18, A1, OLD_PRO, OLD_PRO, LINE, 0x0F, 0x16, 0x41, {0x33, 0x04, 0x03}));
    CHECK(p.type == HPT_UNKNOWN);
    p = analyze(frame(0xCC18, A1, OLD_PRO, OLD_PRO, LINE, 0x0F, 0x17, 0x41, {0x33, 0x04, 0x01, 0x00}));
    CHECK(p.type == HPT_UNKNOWN);

    // The supervision series of the same module (28 B) is still recognised
    p = analyze(frame(0x01AB, A1, OLD_PRO, OLD_PRO, LINE, 0x0F, 0x22, 0x20, {0x33, 0x00}));
    CHECK(p.type == HPT_SUPERVISION_SERIES);
}

static void test_commissioning_probe_in_the_network_test()
{
    // Every module sends a request after it forwarded the start and answers each request it hears.
    // Both carry the broadcast line ID and the module's own line code.
    genius_packet_t p =
        analyze(frame(0x01AB, A1, OLD_BASIS, OLD_BASIS, 0xFFFFFFFFu, 0x0F, 0xC0, 0x20, {0x66, 0x00}));
    CHECK(p.type == HPT_COMMISSIONING_PROBE_REQUEST);
    CHECK(p.line_id == 0xFFFFFFFFu);
    CHECK(p.origin_line_code == A1);

    std::vector<uint8_t> body = {0x66, 0x01};
    body.push_back(uint8_t(OLD_BASIS >> 24));
    body.push_back(uint8_t(OLD_BASIS >> 16));
    body.push_back(uint8_t(OLD_BASIS >> 8));
    body.push_back(uint8_t(OLD_BASIS));
    auto response = frame(0x01AB, A1, OLD_PRO, OLD_PRO, 0xFFFFFFFFu, 0x0F, 0x17, 0x20, body);
    CHECK(response.size() == 32);
    p = analyze(response);
    CHECK(p.type == HPT_COMMISSIONING_PROBE_RESPONSE);
    CHECK(p.origin_id == OLD_PRO && p.line_id == 0xFFFFFFFFu);
    CHECK(p.requester_sn == OLD_BASIS); // whose request the originator heard
}

static void test_short_and_null()
{
    genius_packet_t p;
    CHECK(!genius_analyze_packet(nullptr, 29, &p));
    const uint8_t shortFrame[10] = {0x02};
    CHECK(genius_analyze_packet(shortFrame, sizeof(shortFrame), &p));
    CHECK(p.type == HPT_UNKNOWN);
}

int main()
{
    test_network_test_of_an_old_fm_pro();
    test_line_test_frames();
    test_mount_event();
    test_commissioning_probe_in_the_network_test();
    test_short_and_null();
    std::printf("%d checks, %d failed\n", g_checks, g_failed);
    return g_failed ? 1 : 0;
}
