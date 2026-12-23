#ifndef EventEndpoint_h
#define EventEndpoint_h

/**
 *   ESP32 SvelteKit
 *
 *   A simple, secure and extensible framework for IoT projects for ESP32 platforms
 *   with responsive Sveltekit front-end built with TailwindCSS and DaisyUI.
 *   https://github.com/theelims/ESP32-sveltekit
 *
 *   Copyright (C) 2018 - 2023 rjwats
 *   Copyright (C) 2023 - 2025 theelims
 *
 *   All Rights Reserved. This software may be modified and distributed under
 *   the terms of the LGPL v3 license. See the LICENSE file for details.
 **/

#include <EventSocket.h>
#include <PsychicHttp.h>
#include <SecurityManager.h>
#include <StatefulService.h>

template <class T>
class EventEndpoint
{
public:
    /**
     * @param acceptUpdates Whether a client may change the state by sending the event. The event socket only
     *                      knows that a client is signed in, not whether it is an administrator - a state that
     *                      only administrators may change (its HTTP endpoint is IS_ADMIN) must pass false: the
     *                      event then only reports the state.
     * @param predicate     Who may subscribe to the event. A state that only administrators may read over
     *                      HTTP must pass IS_ADMIN, or every signed-in user reads it here.
     */
    EventEndpoint(JsonStateReader<T> stateReader,
                  JsonStateUpdater<T> stateUpdater,
                  StatefulService<T> *statefulService,
                  EventSocket *socket, const char *event,
                  bool acceptUpdates = true,
                  AuthenticationPredicate predicate = nullptr) : _stateReader(stateReader),
                                               _stateUpdater(stateUpdater),
                                               _statefulService(statefulService),
                                               _socket(socket),
                                               _event(event),
                                               _acceptUpdates(acceptUpdates),
                                               _predicate(predicate)
    {
        _statefulService->addUpdateHandler([&](const String &originId)
                                           { syncState(originId); },
                                           false);
    }

    void begin()
    {
        _socket->registerEvent(_event, _predicate);
        if (_acceptUpdates)
            _socket->onEvent(_event, std::bind(&EventEndpoint::updateState, this, std::placeholders::_1, std::placeholders::_2));
        _socket->onSubscribe(_event, [&](const String &originId)
                             { syncState(originId, true); });
    }

private:
    JsonStateReader<T> _stateReader;
    JsonStateUpdater<T> _stateUpdater;
    StatefulService<T> *_statefulService;
    EventSocket *_socket;
    const char *_event;
    bool _acceptUpdates;
    AuthenticationPredicate _predicate;

    void updateState(JsonObject &root, int originId)
    {
        _statefulService->update(root, _stateUpdater, String(originId));
    }

    void syncState(const String &originId, bool sync = false)
    {
        JsonDocument jsonDocument;
        JsonObject root = jsonDocument.to<JsonObject>();
        _statefulService->read(root, _stateReader);
        JsonObject jsonObject = jsonDocument.as<JsonObject>();
        _socket->emitEvent(_event, jsonObject, originId.c_str(), sync);
    }
};

#endif
