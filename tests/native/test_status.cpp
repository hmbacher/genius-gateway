// Host-side unit tests for src/GeniusDeviceStatus.h (activity log of a device).
// Build and run: tests/native/run.ps1, or with g++:
//   g++ -std=c++17 -Wall -Wextra -I src tests/native/test_status.cpp -o test_status && ./test_status

#include <GeniusDeviceStatus.h>
#include <GeniusPacket.h>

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

static const time_t T0 = 1764612000; // 2025-12-01, a valid time

static size_t countMountEvents(const GeniusDeviceStatus &status)
{
    size_t n = 0;
    for (const GeniusDeviceEvent &event : status.events)
        if (event.type == GDE_MOUNT_EVENT)
            n++;
    return n;
}

static void test_mount_event_copies()
{
    // Taken off its base: the copies of the next seconds are one event
    GeniusDeviceStatus status;
    CHECK(status.logMountEvent(GENIUS_MOUNT_EVENT_DISMOUNTED, T0));
    CHECK(!status.logMountEvent(GENIUS_MOUNT_EVENT_DISMOUNTED, T0 + 1));
    CHECK(!status.logMountEvent(GENIUS_MOUNT_EVENT_DISMOUNTED, T0 + 3));
    CHECK(countMountEvents(status) == 1);
    CHECK(status.events.back().value == GENIUS_MOUNT_EVENT_DISMOUNTED);
    CHECK(status.events.back().time == T0);
    CHECK(status.events.back().set == 0 && status.events.back().cleared == 0);

    // Put back 18 s later: a new event, and its copies are one event as well
    CHECK(status.logMountEvent(GENIUS_MOUNT_EVENT_MOUNTED, T0 + 18));
    CHECK(!status.logMountEvent(GENIUS_MOUNT_EVENT_MOUNTED, T0 + 18));
    CHECK(countMountEvents(status) == 2);
    CHECK(status.events.back().value == GENIUS_MOUNT_EVENT_MOUNTED);

    // Taken off again right away: only the newest mount event decides, so this is new
    CHECK(status.logMountEvent(GENIUS_MOUNT_EVENT_DISMOUNTED, T0 + 25));
    CHECK(countMountEvents(status) == 3);
}

static void test_mount_event_repeated_later()
{
    // The same event later than the copy time is a new one (e.g. the "put back" in between was not received)
    GeniusDeviceStatus status;
    CHECK(status.logMountEvent(GENIUS_MOUNT_EVENT_DISMOUNTED, T0));
    CHECK(!status.logMountEvent(GENIUS_MOUNT_EVENT_DISMOUNTED, T0 + GENIUS_MOUNT_EVENT_COPY_S));
    CHECK(status.logMountEvent(GENIUS_MOUNT_EVENT_DISMOUNTED, T0 + GENIUS_MOUNT_EVENT_COPY_S + 1));
    CHECK(countMountEvents(status) == 2);
}

static void test_mount_event_other_entries_in_between()
{
    // Entries of another kind in between do not end the copy time
    GeniusDeviceStatus status;
    CHECK(status.logMountEvent(GENIUS_MOUNT_EVENT_DISMOUNTED, T0));
    status.addEvent({T0 + 1, GDE_STATUS_PACKET, GENIUS_STATUS_DISMOUNT, 0, 0});
    CHECK(!status.logMountEvent(GENIUS_MOUNT_EVENT_DISMOUNTED, T0 + 2));
    CHECK(countMountEvents(status) == 1);
    CHECK(status.events.size() == 2);
}

static void test_mount_event_without_clock()
{
    // Without a valid clock the copies cannot be told from a new event: the same event counts as a copy
    GeniusDeviceStatus status;
    CHECK(status.logMountEvent(GENIUS_MOUNT_EVENT_DISMOUNTED, 100));
    CHECK(!status.logMountEvent(GENIUS_MOUNT_EVENT_DISMOUNTED, 5000));
    CHECK(status.logMountEvent(GENIUS_MOUNT_EVENT_MOUNTED, 5001));
    CHECK(countMountEvents(status) == 2);

    // An entry from before the clock was set cannot be dated against a later report: the same event is a copy
    GeniusDeviceStatus status2;
    CHECK(status2.logMountEvent(GENIUS_MOUNT_EVENT_REMOVED, 100));
    CHECK(!status2.logMountEvent(GENIUS_MOUNT_EVENT_REMOVED, T0));
    CHECK(countMountEvents(status2) == 1);
}

static void test_mount_event_does_not_touch_flags()
{
    // A mount event is a log entry only: the dismount flag stays as it was reported by status changes
    GeniusDeviceStatus status;
    status.apply(GENIUS_STATUS_DISMOUNT, 0, T0, GDE_STATUS_PACKET);
    CHECK(status.logMountEvent(GENIUS_MOUNT_EVENT_MOUNTED, T0 + 60));
    CHECK(status.activeMask() == GENIUS_STATUS_DISMOUNT);
    GeniusDeviceStatus status2;
    CHECK(status2.logMountEvent(GENIUS_MOUNT_EVENT_DISMOUNTED, T0));
    CHECK(status2.knownMask() == 0);
}

static void test_mount_event_ring_buffer()
{
    // Mount events take part in the ring buffer like every other entry
    GeniusDeviceStatus status;
    for (int i = 0; i < GENIUS_MAX_DEVICE_EVENTS + 5; i++)
        status.logMountEvent(i % 2 ? GENIUS_MOUNT_EVENT_MOUNTED : GENIUS_MOUNT_EVENT_DISMOUNTED, T0 + i * 10);
    CHECK(status.events.size() == GENIUS_MAX_DEVICE_EVENTS);
    CHECK(status.events.front().time == T0 + 5 * 10);
}

int main()
{
    test_mount_event_copies();
    test_mount_event_repeated_later();
    test_mount_event_other_entries_in_between();
    test_mount_event_without_clock();
    test_mount_event_does_not_touch_flags();
    test_mount_event_ring_buffer();

    std::printf("%d checks, %d failed\n", g_checks, g_failed);
    return g_failed ? 1 : 0;
}
