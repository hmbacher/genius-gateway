#ifndef PsychicClient_h
#define PsychicClient_h

#include "PsychicCore.h"

/*
* PsychicClient :: Generic wrapper around the ESP-IDF socket
*/

class PsychicClient {
  protected:
    httpd_handle_t _server;
    int _socket;
    uint32_t _serial; // tells this connection from an earlier one with the same socket number
    IPAddress _remoteIP; // read when the client is created: a connection that has ended tells it no more
    bool _remoteKnown;

  public:
    PsychicClient(httpd_handle_t server, int socket);
    ~PsychicClient();

    //no idea if this is the right way to do it or not, but lets see.
    //pointer to our derived class (eg. PsychicWebSocketConnection)
    void *_friend;

    bool isNew = false;

    // Set by the server task once close() took effect: nothing is read from the connection any more
    bool closing = false;

    // Set once the HTTP server has asked itself to close this connection: it is not asked again
    // (see httpd_sess_trigger_close in PsychicClient.cpp)
    bool closeQueued = false;

    bool operator==(PsychicClient& rhs) const { return _socket == rhs.socket(); }

    httpd_handle_t server();
    int socket();
    uint32_t serial();
    esp_err_t close();

    IPAddress localIP();
    IPAddress remoteIP();
};

#endif