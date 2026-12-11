#include "PsychicClient.h"
#include "PsychicHttpServer.h"
#include <lwip/sockets.h>

// Only the server task creates clients
static uint32_t nextSerial = 0;

PsychicClient::PsychicClient(httpd_handle_t server, int socket) :
  _server(server),
  _socket(socket),
  _serial(++nextSerial),
  _friend(NULL),
  isNew(false)
{}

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

IPAddress PsychicClient::remoteIP()
{
  IPAddress address(0,0,0,0);

  char ipstr[INET6_ADDRSTRLEN];
  struct sockaddr_in6 addr;   // esp_http_server uses IPv6 addressing
  socklen_t addr_size = sizeof(addr);

  if (getpeername(_socket, (struct sockaddr *)&addr, &addr_size) < 0) {
    ESP_LOGE(PH_TAG, "Error getting client IP");
    return address;
  }

  // Convert to IPv4 string
  inet_ntop(AF_INET, &addr.sin6_addr.un.u32_addr[3], ipstr, sizeof(ipstr));
  //ESP_LOGD(PH_TAG, "Client Remote IP => %s", ipstr);
  address.fromString(ipstr);

  return address;
}