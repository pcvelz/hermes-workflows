"""gateway-watch: one alert per outage, one recovery notice, retry on a failed send."""
import importlib.util
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "services" / "gateway-watch" / "watch.py"
spec = importlib.util.spec_from_file_location("gateway_watch", SRC)
gw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gw)

FRESH = {"down_since": None, "alerted": False}


def run(ticks):
    """ticks: list of (running, now). Returns the sent titles."""
    sent, state = [], FRESH
    for running, now in ticks:
        state, _ = gw.step(running, state, now, lambda t, b: sent.append(t))
    return sent


def test_up_is_silent():
    assert run([(True, 0), (True, 300)]) == []


def test_short_outage_is_silent():
    assert run([(False, 0), (False, 300), (True, 600)]) == []


def test_one_alert_then_one_recovery():
    ticks = [(False, 0), (False, 300), (False, 600), (False, 900), (False, 1200), (True, 1500), (True, 1800)]
    assert run(ticks) == ["gateway DOWN", "gateway back"]


def test_failed_send_retries_next_tick():
    calls = []

    def flaky(title, body):
        calls.append(title)
        if len(calls) == 1:
            raise OSError("boom")

    state = {"down_since": 0, "alerted": False}
    try:
        gw.step(False, state, 700, flaky)
    except OSError:
        pass
    assert state["alerted"] is False
    state, _ = gw.step(False, state, 1000, flaky)
    assert state["alerted"] is True and calls == ["gateway DOWN", "gateway DOWN"]


def test_unknown_label_is_down():
    assert gw.gateway_running("org.example.no-such-service") is False
