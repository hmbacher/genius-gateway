---
icon: tabler/brackets-angle
---

# WebSocket Logging Interface

The WebSocket Logger provides real-time streaming of RF packets from the CC1101 radio to connected clients via WebSocket protocol. This enables external tools and the built-in Packet Visualizer to receive and analyze packets as they are captured.

!!! info "Access Required"
    WebSocket Logger settings require **administrator** privileges to view and modify.

## Overview

The WebSocket Logger acts as a bridge between the gateway's RF packet reception and client applications that need real-time packet data. When enabled, all received packets are immediately streamed to connected WebSocket clients, providing live monitoring and analysis capabilities.

![WebSocket Logger with two connected clients](../assets/images/software/gg-gateway-websocket-logger.png)

## :tabler-plug-connected: Status and Connected Clients {#connected-clients}

The upper part of the WebSocket Logger card shows the state of the logger, the settings follow below. The status is updated every two seconds:

- **Status** - *Active*, or *Disabled* when the logger refuses connections
- **URL** - the address logging tools connect to, with the logger token in it; :tabler-copy: copies it with the token (only while active)
- **Logger Token** - the token for tools without a login, with the buttons to show (:tabler-eye:), copy (:tabler-copy:), generate (:tabler-plus:), replace (:tabler-refresh:) and revoke (:tabler-trash:) it - see [Who gets the packet stream](#logger-token) (only while active)

    The page does not show the token unless asked to: dots stand in its place, in its row and in the URL, until :tabler-eye: is clicked - and again at the next visit of the page. Both copy buttons work while it is hidden
- **Connected Clients** - a heading with the number of connected clients, below it one entry per client - logging tools as well as open [Packet Visualizers](packet-visualizer.md), in this browser or elsewhere (only while active):
    - **Name** - *Packet Visualizer* for the built-in one, the name a tool gave itself (see [Naming a client](#naming-a-client)), otherwise the browser or tool from its User-Agent (e.g. *Chrome on Windows*, *Python/3.13 websockets/13.1*)
    - **Address** - IP address and port of the connection, followed by the browser or tool if the client has a name, and by how the client identified itself: *user* and the name, or *logger token*
    - **connected for** - how long the connection has been open; the tooltip shows since when
    - **Packets and data** - radio packets sent to the client since it connected, and their data (80 bytes per packet). Every repetition of a packet is counted, as the logger forwards each one

The counters live in the gateway's memory and start at zero with every connection. Without a connected client the list says **No client connected**:

![WebSocket Logger without a connected client](../assets/images/software/gg-gateway-websocket-logger-no-clients.png)

## :tabler-adjustments: Settings

### Enable WebSocket Logger

**Default:** Enabled

Controls whether the WebSocket logging service is active and accepting client connections.

**When enabled:**

- The WebSocket server accepts connections at `ws://[gateway-ip]/ws/logger`
- All received RF packets are streamed in real-time to connected clients
- The [Packet Visualizer](packet-visualizer.md) can display live packet data
- External tools can connect to receive raw packet streams
- The status shows the WebSocket connection URL and the [connected clients](#connected-clients)

**When disabled:**

- The WebSocket server rejects all connection attempts
- Clients that are still connected are disconnected when the setting is saved
- No packet data is transmitted over WebSocket
- The [Packet Visualizer](packet-visualizer.md) cannot receive live packets (file import still works)
- Reduces system load when real-time monitoring is not needed

## :tabler-key: Who Gets the Packet Stream {#logger-token}

The received radio packets are only sent to clients that identify themselves:

- **Signed-in users** - the [Packet Visualizer](packet-visualizer.md) connects as the user who is signed in, administrator or not. Nothing has to be set up for it.
- **Tools with the logger token** - a recorder or a script has no login. It connects with the logger token, which an administrator generates on this page. The token gives access to the packet stream and to nothing else.

There is one logger token, or none - a new gateway has none. :tabler-plus: generates one, :tabler-refresh: replaces it with a new one, :tabler-trash: revokes it. Replacing and revoking are asked about first: they disconnect the tools that connected with the token; they need the new one.

!!! warning "Upgrading from v1.7.0 or older"
    Up to v1.7.0 any device in the network could read the packet stream without a login. A tool that connected that way is refused now: generate a logger token and add it to the tool's URL.

## WebSocket Connection

When the logger is enabled, a tool connects with the URL the page shows:

```
ws://[gateway-ip-address]/ws/logger?access_token=[logger token]
```

A tool that can set request headers may send the token as `Authorization: Bearer [logger token]` instead - it then stays out of the URL, and with that out of what proxies and tools write to their logs.

### Connection Details

- **Protocol:** WebSocket (RFC 6455)
- **Data Format:** Binary (raw packet data structure)
- **Authentication:** the logger token, or the access token of a signed-in user - see [Who gets the packet stream](#logger-token)
- **Path:** `/ws/logger`

### Naming a client {#naming-a-client}

A client can give itself a name with the query parameter `client`, for example `ws://[gateway-ip-address]/ws/logger?client=my-recorder&access_token=[logger token]`. The name is shown in the list of [connected clients](#connected-clients) (up to 32 characters; letters, digits, spaces and punctuation). The built-in Packet Visualizer connects as `packet-visualizer`.

### Data Structure

Each WebSocket message contains the complete `cc1101_packet_t` structure (80 bytes total):

| Offset | Size<br>(incl. padding) | Type | Description |
|--------|------|------|-------------|
| 0 | 8 bytes | uint64_t | Packet reception timestamp (microseconds) |
| 8 | 64 bytes | uint8_t[64] | *RX FIFO buffer*<br>*Byte 8+ 0*: Packet length byte from CC1101 (number of bytes following, including status bytes)<br>*Byte 8+ 1 to byte 8+ length*: Actual packet data, see [Genius Plus X Packets](../reverse-engineering/protocol-analysis.md#genius-plus-x-packets)<br>*Byte 8+ length+1*: RSSI<br>*Byte 8+ length+2*: LQI/CRC   |
| 72 | 4 bytes | uint8_t* | Pointer to packet data within buffer (client-side: ignore/treat as reserved) |
| 76 | 4 bytes | size_t | Packet data length (number of data bytes, excluding status bytes) |

## Use Cases

### Built-in Packet Visualizer

The [Packet Visualizer](packet-visualizer.md) uses the WebSocket Logger internally to display live packet data with interpretation and highlighting. This is the primary use case for most users.

### External Analysis Tools

Developers and researchers can create custom tools that connect to the WebSocket to:

- Capture packet streams for offline analysis
- Implement custom packet filtering or alerting
- Integrate with other monitoring systems
- Perform protocol research and reverse engineering

### API Integration

For detailed information about WebSocket API usage and integration, see [WebSocket API](../api/websocket-api.md#wslogger-packet-stream).

## Performance Considerations

The WebSocket Logger is designed for diagnostic and development purposes. Consider the following when enabling it:

1. **The reception does not wait for the clients:** since v1.7.0 a task of its own sends the packets. A client that cannot keep up is left out packets, and is disconnected if it takes nothing for a second - the gateway itself misses none
2. **Every repetition is sent:** a radio message is repeated a few hundred times, and each copy goes to every client - 80 bytes each
3. **Connections are limited:** the gateway holds up to 16 HTTP and WebSocket connections at once, see [WebSocket API](../api/websocket-api.md#wslogger-packet-stream)

## Related Documentation

- [Packet Visualizer](packet-visualizer.md) - Built-in tool for real-time packet analysis
- [MQTT Topics](../api/mqtt-topics.md) - MQTT integration and message formats
- [Protocol Analysis](../reverse-engineering/protocol-analysis.md) - Packet structure and field definitions
- [Gateway Settings](gateway-settings.md) - Configure packet processing behavior