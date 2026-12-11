/**
 * Keeps a close() that waits for its data from waiting for good.
 *
 * The web server closes its connections with SO_LINGER (enable_so_linger in main.cpp): close()
 * returns when the client has acknowledged what was sent to it, or after the linger time. lwIP
 * does that by starting the close - which sends the FIN - and waiting for one of its callbacks
 * (data acknowledged, the 500 ms poll, an error) to finish it.
 *
 * One way through the close has no such callback. If the client has ended its side first, the
 * connection goes to LAST_ACK when the FIN is sent. When the client then acknowledges the data
 * and the FIN in two packets, the first one finds the FIN still open and keeps waiting, and the
 * second one frees the connection without telling anybody: an acknowledged FIN is not reported
 * as "data sent", a freed connection is not polled, and no error is raised for a connection the
 * application has closed. close() never returns. With the web server that is its one task - no
 * request is answered any more until the device is restarted.
 *
 * A proxy in front of the gateway ends every WebSocket this way: close frame and FIN together,
 * the gateway answers the close frame (2 bytes) and closes at once. Seen on 2026-12-11.
 *
 * The other ways are covered: a connection the gateway closes first stays in the polled list
 * until it reaches TIME_WAIT, and lwIP polls it once more there.
 *
 * So for a lingering close of a connection the client has ended already, the FIN waits until
 * the data is acknowledged: the call that would start the close returns as if it had, lwIP waits
 * as before - the connection is still polled and reports its acknowledgements - and its next
 * call, with nothing left to acknowledge, closes for real and ends the wait at once. If the
 * acknowledgement does not come, lwIP aborts the connection at the linger time, as it always did.
 *
 * tcp_close_ext() is called with rst_on_unacked_data == 0 by the lingering close of the socket
 * layer only (api_msg.c); tcp_close() calls it from inside lwIP and is not routed here.
 *
 * Needs the linker flag -Wl,--wrap=tcp_close_ext, set together with LWIP_LINGER_CLOSE_WRAPPED in
 * platformio.ini. tests/regression/device/test_half_closed_client.py shows the hang without it.
 */
#include <lwip/opt.h>
#include <lwip/tcp.h>

#if defined(LWIP_LINGER_CLOSE_WRAPPED)

extern "C"
{
    err_t __real_tcp_close_ext(struct tcp_pcb *pcb, u8_t rst_on_unacked_data);

    err_t __wrap_tcp_close_ext(struct tcp_pcb *pcb, u8_t rst_on_unacked_data)
    {
        if (rst_on_unacked_data == 0 && pcb != NULL && pcb->state == CLOSE_WAIT)
        {
            return ERR_OK;
        }
        return __real_tcp_close_ext(pcb, rst_on_unacked_data);
    }
}

#elif LWIP_SO_LINGER
#error "lwIP is built with SO_LINGER, but the build flags -D LWIP_LINGER_CLOSE_WRAPPED and -Wl,--wrap=tcp_close_ext are missing: a client that ends its side of a connection first can stop the web server for good. See src/LingerClose.cpp."
#endif
