#include "PsychicClient.h"
#include "PsychicHttpServer.h"
#include <lwip/sockets.h>

// Only the server task creates clients
static uint32_t nextSerial = 0;

// The address of the other end of a connection. False if the connection has none (any more).
static bool addressOfPeer(int socket, IPAddress &address)
{
  char ipstr[INET6_ADDRSTRLEN];
  struct sockaddr_in6 addr;   // esp_http_server uses IPv6 addressing
  socklen_t addr_size = sizeof(addr);

  if (getpeername(socket, (struct sockaddr *)&addr, &addr_size) < 0)
    return false;

  // Convert to IPv4 string
  inet_ntop(AF_INET, &addr.sin6_addr.un.u32_addr[3], ipstr, sizeof(ipstr));
  address.fromString(ipstr);
  return true;
}

PsychicClient::PsychicClient(httpd_handle_t server, int socket) :
  _server(server),
  _socket(socket),
  _serial(++nextSerial),
  _remoteIP(0,0,0,0),
  _friend(NULL),
  isNew(false)
{
  _remoteKnown = addressOfPeer(socket, _remoteIP);
}

PsychicClient::~PsychicClient() {
}

httpd_handle_t PsychicClient::server() {
  return _server;
}

int PsychicClient::socket() {
  return _socket;
}

uint32_t PsychicClient::serial() {
  return _serial;
}

// A close that was asked for, on its way to the server task
struct PsychicCloseRequest {
  httpd_handle_t server;
  int socket;
  uint32_t serial;
};

// Runs in the server task, the only one that opens and closes connections
static void closeIfStillTheSame(void *arg)
{
  PsychicCloseRequest *wanted = (PsychicCloseRequest *)arg;
  PsychicHttpServer *server = (PsychicHttpServer *)httpd_get_global_user_ctx(wanted->server);
  PsychicClient *client = server != NULL ? server->getClient(wanted->socket) : NULL;
  if (client != NULL && client->serial() == wanted->serial && !client->closing)
  {
    // The connection is shut down, not closed: the socket number stays taken. The server finds the
    // connection ended at its next read and takes the session down the regular way - close
    // callbacks first, then the socket.
    client->closing = true;
    shutdown(wanted->socket, SHUT_RDWR);
  }
  delete wanted;
}

// Safe to call from any task, and more than once.
//
// Not httpd_sess_trigger_close(): it queues the close for the place the connection has in the
// session table of the server, not for the connection. If the connection ends by itself before the
// server task gets to the queue - the usual case, as a close is mostly asked for because a send
// failed - and a new connection is accepted meanwhile, the new one gets that place (and the socket
// number) and is closed right at its handshake. Here the server task looks the client up again and
// only acts if it is still this connection.
esp_err_t PsychicClient::close()
{
  PsychicCloseRequest *wanted = new PsychicCloseRequest{_server, _socket, _serial};
  esp_err_t err = httpd_queue_work(_server, closeIfStillTheSame, wanted);
  if (err != ESP_OK)
    delete wanted;

  return err;
}

/**
 * One close per connection, however often the HTTP server asks for it.
 *
 * When a WebSocket ends - the client sends a close frame, or reading from the connection fails -
 * the HTTP server marks the connection and calls httpd_sess_trigger_close() for it. That queues a
 * close for the place the connection has in the session table of the server, not for the
 * connection; the server task works the queue off one entry per round. And the server calls it
 * again in every round in which it comes across the marked connection, until the first entry is
 * worked off. That one closes the connection. A later one finds the place taken by a connection
 * that was accepted in the meantime, and closes that: a new client is thrown out before it got
 * an answer (4, 9 and 25 of 120 new connections while 1, 2 and 4 WebSockets ended, seen
 * 2026-12-15; a page stayed empty for a second visitor while the first one reloaded his).
 *
 * So the first call for a connection goes through, and the others are dropped: one close is on
 * its way, and nothing else takes a marked connection down before it.
 *
 * Needs the linker flag -Wl,--wrap=httpd_sess_trigger_close, set together with
 * PSYCHIC_HTTPD_CLOSE_WRAPPED in platformio.ini.
 * tests/regression/device/test_new_connection_while_websockets_end.py shows the fault without it.
 */
#if defined(PSYCHIC_HTTPD_CLOSE_WRAPPED)

extern "C"
{
  esp_err_t __real_httpd_sess_trigger_close(httpd_handle_t handle, int sockfd);

  esp_err_t __wrap_httpd_sess_trigger_close(httpd_handle_t handle, int sockfd)
  {
    PsychicHttpServer *server = handle != NULL ? (PsychicHttpServer *)httpd_get_global_user_ctx(handle) : NULL;
    if (server == NULL)
      return __real_httpd_sess_trigger_close(handle, sockfd);

    // Held to the end: the client is not deleted while its mark is set or taken back
    PsychicClientsLock lock(server);
    PsychicClient *client = server->getClient(sockfd);
    if (client == NULL)
      return __real_httpd_sess_trigger_close(handle, sockfd);
    if (client->closeQueued)
      return ESP_OK;

    esp_err_t err = __real_httpd_sess_trigger_close(handle, sockfd);
    client->closeQueued = (err == ESP_OK); // not queued: the server asks again in its next round
    return err;
  }
}

#else
#error "The build flags -D PSYCHIC_HTTPD_CLOSE_WRAPPED and -Wl,--wrap=httpd_sess_trigger_close are missing: a new connection can be closed in place of a WebSocket that ended. See PsychicClient.cpp."
#endif

IPAddress PsychicClient::localIP()
{
  IPAddress address(0,0,0,0);

  char ipstr[INET6_ADDRSTRLEN];
  struct sockaddr_in6 addr;   // esp_http_server uses IPv6 addressing
  socklen_t addr_size = sizeof(addr);

  if (getsockname(_socket, (struct sockaddr *)&addr, &addr_size) < 0) {
    ESP_LOGE(PH_TAG, "Error getting client IP");
    return address;
  }

  // Convert to IPv4 string
  inet_ntop(AF_INET, &addr.sin6_addr.un.u32_addr[3], ipstr, sizeof(ipstr));
  //ESP_LOGD(PH_TAG, "Client Local IP => %s", ipstr);
  address.fromString(ipstr);

  return address;
}

// The address the client had when the connection came. Also right after the client has gone: the
// lines about the end of a connection ask for it, and a connection the client reset has no address
// any more.
IPAddress PsychicClient::remoteIP()
{
  if (_remoteKnown)
    return _remoteIP;

  // Not known at the start (the connection was gone at once) and not kept here: other tasks read
  IPAddress address(0,0,0,0);
  if (!addressOfPeer(_socket, address))
    ESP_LOGD(PH_TAG, "No address for the client of socket %d: the connection has ended", _socket);

  return address;
}
