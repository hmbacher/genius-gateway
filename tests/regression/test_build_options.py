"""Options of the ESP-IDF libraries every build environment needs - no hardware needed.

The libraries are built with the options of an environment (custom_sdkconfig in platformio.ini). An option
that is missing does not stop a build by itself: the firmware is built and misses a function.

From ESP-IDF 5.5.6 on the web server tells of a new WebSocket client through a callback that is only in the
libraries with CONFIG_HTTPD_WS_POST_HANDSHAKE_CB_SUPPORT (up to 5.5.4 it called the handler). Without it
every WebSocket opens and stays silent - no events for the web interface, no packets for the logger. That
is what happened with the first build on the newer platform (2026-12-12): 16 tests of the event stream and
the logger failed.
"""
import os
import re

from bench.env import REPO_ROOT


def environments():
    """The build environments with a board of their own, and the options of each."""
    ini = open(os.path.join(REPO_ROOT, "platformio.ini"), encoding="utf-8").read()
    found = {}
    for name, body in re.findall(r"^\[env:([^\]]+)\]\n(.*?)(?=^\[|\Z)", ini, re.S | re.M):
        if re.search(r"^board\s*=", body, re.M):
            found[name] = [line.split(";")[0].strip() for line in body.splitlines()]
    return found


def test_every_environment_is_told_of_a_new_websocket_client():
    boards = environments()
    assert len(boards) >= 3, sorted(boards)
    for name, options in boards.items():
        assert "CONFIG_HTTPD_WS_POST_HANDSHAKE_CB_SUPPORT=y" in options, name


def test_a_build_without_the_callback_does_not_get_through():
    server = open(os.path.join(REPO_ROOT, "lib", "PsychicHttp", "src", "PsychicHttpServer.cpp"), encoding="utf-8").read()
    assert re.search(r"#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL\(5, 5, 6\) && "
                     r"!defined\(CONFIG_HTTPD_WS_POST_HANDSHAKE_CB_SUPPORT\)\s*\n#error", server)
    assert "my_uri.ws_post_handshake_cb = PsychicEndpoint::requestCallback;" in server


def test_the_libraries_of_every_environment_log_up_to_debug():
    for name, options in environments().items():
        assert "CONFIG_LOG_MAXIMUM_LEVEL_DEBUG=y" in options, name
