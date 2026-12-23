/**
 * Keeps the MQTT client from ending the connection in the middle of a message.
 *
 * The task of the MQTT client reads what has arrived without waiting, sends one queued message
 * and then waits for incoming data - up to CONFIG_MQTT_POLL_READ_TIMEOUT_MS. That wait is set to
 * 20 ms (platformio.ini), as everything the firmware publishes asynchronously leaves at one
 * message per pass.
 *
 * The same time is all a message gets to arrive in full. If the client has read the beginning of
 * a message and its next pass finds nothing more, it reports "Network timeout while reading MQTT
 * message" and ends the connection. With the 1000 ms the wait has by default that is a stalled
 * connection. With 20 ms it is an ordinary pause between two TCP segments: a broker that sends
 * with the Nagle algorithm holds the last, short segment of a burst back until what it sent
 * before is acknowledged, and lwIP acknowledges a single segment only at its next timer tick -
 * up to 250 ms later. A message that lies across that border is cut in two for that long.
 *
 * Bursts longer than one TCP segment arrive whenever the gateway subscribes to retained topics:
 * the search for leftovers after every connect, the v1.8.0 id switch of the sub-devices
 * (HAService). Seen on 2026-12-14: two of five such searches ended the connection.
 *
 * So a read that continues a message waits for it - MID_MESSAGE_WAIT_MS, the time the client
 * allows by default - instead of returning at once. The reads the client does without waiting
 * are told apart by where they write: the first byte of a message goes to the start of the
 * receive buffer, everything that continues it behind that. A read for the first byte still
 * returns at once, so a pass without incoming data takes no longer than before.
 *
 * Only the MQTT client reads without waiting (mqtt_process_receive); every other read of a
 * transport names a time and is passed on as it is.
 *
 * Needs the linker flag -Wl,--wrap=esp_transport_read, set together with
 * MQTT_MID_MESSAGE_WAIT_WRAPPED in platformio.ini.
 * tests/regression/device/test_ha_own_devices.py and the upgrade stage (upgrade/test_upgrade.py)
 * receive such bursts and check that the connection stays.
 */
#include <sdkconfig.h>
#include <esp_transport.h>

#if defined(MQTT_MID_MESSAGE_WAIT_WRAPPED)

static const int MID_MESSAGE_WAIT_MS = 1000;
// More than any receive buffer: a read further away belongs to another buffer
static const int MAX_BUFFER_BYTES = 64 * 1024;

extern "C"
{
    int __real_esp_transport_read(esp_transport_handle_t t, char *buffer, int len, int timeout_ms);

    int __wrap_esp_transport_read(esp_transport_handle_t t, char *buffer, int len, int timeout_ms)
    {
        // Only the task of the MQTT client comes here with timeout_ms == 0: no lock needed
        static esp_transport_handle_t transport = nullptr;
        static char *start = nullptr;

        if (timeout_ms == 0 && t != nullptr && buffer != nullptr)
        {
            if (t != transport || buffer < start || buffer - start > MAX_BUFFER_BYTES)
            {
                transport = t; // the first read of a client is the one for the first byte
                start = buffer;
            }
            if (buffer > start)
                timeout_ms = MID_MESSAGE_WAIT_MS;
        }
        return __real_esp_transport_read(t, buffer, len, timeout_ms);
    }
}

#elif defined(CONFIG_MQTT_POLL_READ_TIMEOUT_MS) && CONFIG_MQTT_POLL_READ_TIMEOUT_MS < 1000
#error "The MQTT client waits less than a second for incoming data (CONFIG_MQTT_POLL_READ_TIMEOUT_MS), but the build flags -D MQTT_MID_MESSAGE_WAIT_WRAPPED and -Wl,--wrap=esp_transport_read are missing: a message that arrives in two TCP segments would end the MQTT connection. See src/MqttMidMessageWait.cpp."
#endif
