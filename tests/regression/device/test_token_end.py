"""The access tokens of a user end when the password of that user changes.

Up to v1.7.0 a token held nothing but the name of the user and the administrator flag: every sign-in gave the
same token, and it stayed valid whatever happened to the password. A token now names the number of its user,
and a new password gives the user a new number. The other users keep their tokens, and so does everybody
across the update that brought the numbers (no number, as before).

A made-up user is added to the users of Dev-GG and removed again; the users found are written back as they
were - same names and passwords, so their tokens stay.
"""
import time

import pytest

from bench.events import EventStream
from bench.gateway import Gateway

pytestmark = pytest.mark.device

SETTINGS = "/rest/securitySettings"
VERIFY = "/rest/verifyAuthorization"
USER = "gg-test-token"
FIRST, SECOND = "gg-test-first-password", "gg-test-second-password"


def token_of(gateway):
    return gateway.session.headers["Authorization"].split(" ", 1)[1]


def valid(gateway):
    return gateway.request("GET", VERIFY).status_code == 200


def users_with(found, password):
    """The users as found, plus the made-up one with this password (None: without it)."""
    users = [u for u in found["users"] if u["username"] != USER]
    if password is not None:
        users.append({"username": USER, "password": password, "admin": False})
    return dict(found, users=users)


@pytest.fixture
def security(dev_gg):
    """The security settings as found; whatever a test did to the users is undone."""
    found = dev_gg.get(SETTINGS)
    assert USER not in [u["username"] for u in found["users"]], "the made-up user is a leftover of an earlier run"
    try:
        yield found
    finally:
        dev_gg.post(SETTINGS, users_with(found, None))
        # Never print the settings: they hold the passwords
        assert [u["username"] for u in dev_gg.get(SETTINGS)["users"]] == [u["username"] for u in found["users"]]


def test_a_new_password_ends_the_tokens_of_that_user(dev_gg, guest_gg, security):
    dev_gg.post(SETTINGS, users_with(security, FIRST))
    user = Gateway(dev_gg.base, USER, FIRST)
    old_token = token_of(user)
    assert valid(user)

    with EventStream(user, "rssi") as stream:
        assert stream.wait("rssi", timeout=5) is not None

        dev_gg.post(SETTINGS, users_with(security, FIRST))  # saved again, nothing changed
        time.sleep(1)
        assert valid(user), "saving the users without a change ended a token"
        assert stream.wait("rssi", since=time.time(), timeout=5) is not None, "... or closed the connection"

        dev_gg.post(SETTINGS, users_with(security, SECOND))
        assert not valid(user), "the token outlived the password it was issued for"
        time.sleep(3)
        t = time.time()
        time.sleep(3)
        assert not stream.since(t, "rssi"), "the open connection of the old token still gets events"

    try:
        with EventStream(user, "rssi") as again:  # the old token
            time.sleep(3)
            assert not again.events, "a new connection with the old token gets events"
    except ConnectionError:
        pass  # refused right away

    assert valid(dev_gg) and valid(guest_gg), "the tokens of the other users are not touched"

    renewed = Gateway(dev_gg.base, USER, SECOND)
    assert valid(renewed) and token_of(renewed) != old_token


def test_a_user_created_again_does_not_revive_old_tokens(dev_gg, security):
    dev_gg.post(SETTINGS, users_with(security, FIRST))
    user = Gateway(dev_gg.base, USER, FIRST)
    assert valid(user)
    dev_gg.post(SETTINGS, users_with(security, None))
    assert not valid(user), "the token of a deleted user"
    dev_gg.post(SETTINGS, users_with(security, FIRST))  # same name, same password
    assert not valid(user), "the token of the deleted user is valid for its successor"
    assert valid(Gateway(dev_gg.base, USER, FIRST))


@pytest.mark.slow
def test_the_numbers_survive_a_restart(dev_gg, security):
    """Stored with the users: without that a restart would make the old token valid and the new one invalid."""
    dev_gg.post(SETTINGS, users_with(security, FIRST))
    old = Gateway(dev_gg.base, USER, FIRST)
    dev_gg.post(SETTINGS, users_with(security, SECOND))
    new = Gateway(dev_gg.base, USER, SECOND)
    assert valid(new) and not valid(old)
    time.sleep(6)  # the file is written
    dev_gg.restart()
    assert valid(dev_gg), "the administrator's own token"
    assert valid(new), "the token issued after the password change"
    assert not valid(old), "the token from before the password change is valid again"


def test_the_numbers_are_not_part_of_the_api(dev_gg, security):
    """They are stored, not shown: the endpoint answers as before, and numbers in a request are ignored."""
    dev_gg.post(SETTINGS, users_with(security, FIRST))
    user = Gateway(dev_gg.base, USER, FIRST)
    shown = dev_gg.get(SETTINGS)
    assert "token_counter" not in shown and all(set(u) == {"username", "password", "admin"} for u in shown["users"])
    forged = users_with(security, SECOND)
    forged["users"][-1]["token_version"] = 0
    dev_gg.post(SETTINGS, forged)
    assert not valid(user), "a number in the request kept an old token alive"
