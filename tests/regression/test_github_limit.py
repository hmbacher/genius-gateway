"""GitHub's limit of requests in the suite - no hardware, no request to GitHub: a test that needs GitHub's
answer waits out a used-up limit and goes on; it is not skipped, and it fails for any other failure."""
import pytest

from bench import github
from bench.run import RUN_INFO

NOW = 1_800_000_000.0
RELEASE = {"success": True, "version": "1.2.3"}
LIMITED = {"success": False, "error_code": "rate_limited", "error": "limit", "retry_at": NOW + 600}
UNREACHABLE = {"success": False, "error_code": "unreachable", "error": "The gateway cannot reach GitHub"}


class Gateway:
    """Answers /rest/github-release with the answers given, one after the other."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def get(self, path, timeout=None):
        self.asked.append(path)
        return self.answers.pop(0)


@pytest.fixture
def clock(monkeypatch):
    """A clock that jumps instead of sleeping: clock["slept"] lists the waits in seconds."""
    state = {"now": NOW, "slept": [], "budget": (60, NOW + 3600)}

    def sleep(seconds):
        state["slept"].append(seconds)
        state["now"] += seconds
        state["budget"] = (60, state["now"] + 3600)  # the hour is over: GitHub answers again

    monkeypatch.setattr(github.time, "time", lambda: state["now"])
    monkeypatch.setattr(github.time, "sleep", sleep)
    monkeypatch.setattr(github, "budget", lambda: state["budget"])
    monkeypatch.setattr(github, "say", lambda text: state.setdefault("said", []).append(text))
    monkeypatch.delitem(RUN_INFO, github.WAITED, raising=False)
    yield state
    RUN_INFO.pop(github.WAITED, None)


def test_enough_requests_left_no_wait(clock):
    gateway = Gateway(RELEASE)
    assert github.release(gateway) == RELEASE
    assert clock["slept"] == [] and gateway.asked == ["/rest/github-release"]


def test_limit_used_up_waits_until_the_hour_is_over_and_goes_on(clock):
    clock["budget"] = (1, NOW + 1500)
    gateway = Gateway(RELEASE)
    assert github.release(gateway, all_releases=True) == RELEASE
    assert clock["slept"] == [1510], "until GitHub's hour ends, and a little"
    assert gateway.asked == ["/rest/github-release?all=true"], "the gateway is only asked once GitHub answers"
    assert "the run goes on at" in clock["said"][0]
    assert RUN_INFO[github.WAITED].startswith("25 min"), "the summary of the run names the wait"


def test_gateway_meets_the_limit_the_bench_did_not_see(clock):
    """The bench may reach GitHub from another address than the gateway: then the time the gateway names counts."""
    gateway = Gateway(LIMITED, RELEASE)
    assert github.release(gateway) == RELEASE
    assert clock["slept"] == [610]
    assert len(gateway.asked) == 2


def test_wait_is_never_longer_than_a_good_hour(clock):
    clock["budget"] = (0, NOW + 5 * 3600)
    github.wait_for_budget()
    assert clock["slept"] == [65 * 60]


def test_another_failure_fails_the_test_and_is_not_waited_for(clock):
    gateway = Gateway(UNREACHABLE)
    with pytest.raises(pytest.fail.Exception, match="unreachable"):
        github.release(gateway)
    assert clock["slept"] == []


def test_github_not_reachable_from_the_bench_leaves_it_to_the_gateway(clock, monkeypatch):
    monkeypatch.setattr(github, "budget", lambda: None)
    assert github.release(Gateway(RELEASE)) == RELEASE
    assert clock["slept"] == []
