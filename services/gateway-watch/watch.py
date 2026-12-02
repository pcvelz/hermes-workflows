#!/usr/bin/env python3
"""Gateway downtime alert -> ntfy push.

Runs from launchd on an interval. Asks launchd whether the chat gateway job is
running; when it has not been running for DOWN_AFTER seconds (default 600) it
sends ONE ntfy alert for that outage, and ONE recovery notice when the job is
back. State lives in a small JSON file so a run is stateless otherwise. A
failed send is retried on the next tick (the state is only advanced on success).

Settings (env, set by the installer from services/services.yaml):
  GATEWAY_LABEL       launchd label to watch (e.g. ai.hermes.gateway-private)
  GATEWAY_DOWN_AFTER  seconds of continuous downtime before the alert (default 600)
  GATEWAY_WATCH_STATE state file (default $HERMES_HOME/gateway-watch/state.json)
Account-bound values come from key files, reusing the kanban-ntfy-notifier set
(server, topic, keychain-account, keychain-service); see services/_shared/keyfile.py.
Values are never logged.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.join(_HERE, "..", "_shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from keyfile import KeyFileError, read_key_env  # noqa: E402

HERMES_HOME = os.environ.get("HERMES_HOME", "").strip() or os.path.expanduser("~/.hermes")
STATE = os.environ.get("GATEWAY_WATCH_STATE", os.path.join(HERMES_HOME, "gateway-watch", "state.json"))
DOWN_AFTER = int(os.environ.get("GATEWAY_DOWN_AFTER", "600"))


def gateway_running(label):
    """True when launchd reports the job loaded with a live pid."""
    proc = subprocess.run(
        ["/bin/launchctl", "print", f"gui/{os.getuid()}/{label}"],
        capture_output=True, text=True, timeout=15,
    )
    if proc.returncode != 0:
        return False  # not loaded at all
    return bool(re.search(r"^\s*pid = \d+", proc.stdout, re.M))


def load_state():
    try:
        with open(STATE) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"down_since": None, "alerted": False}


def save_state(state):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh)
    os.replace(tmp, STATE)


def ntfy_token(account, service):
    proc = subprocess.run(
        ["/usr/bin/security", "find-generic-password", "-a", account, "-s", service, "-w"],
        capture_output=True, text=True, timeout=10,
    )
    if proc.returncode != 0:
        raise RuntimeError("ntfy token not found in the Keychain item named by the key files")
    return proc.stdout.strip()


def notify(keys, title, body):
    """POST to ntfy. Returns the HTTP status."""
    req = urllib.request.Request(
        f"{keys['server']}/{keys['topic']}",
        data=body.encode(),
        headers={
            "Title": title.encode("ascii", "ignore").decode(),
            "Authorization": f"Bearer {ntfy_token(keys['account'], keys['service'])}",
            "Priority": "high",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.status


def load_keys():
    base = "keys/kanban-ntfy-notifier"
    return {
        "server": read_key_env("KEY_SERVER", f"{base}/server").rstrip("/"),
        "topic": read_key_env("KEY_TOPIC", f"{base}/topic"),
        "account": read_key_env("KEY_KEYCHAIN_ACCOUNT", f"{base}/keychain-account"),
        "service": read_key_env("KEY_KEYCHAIN_SERVICE", f"{base}/keychain-service"),
    }


def step(running, state, now, send):
    """One tick. Returns (new_state, message or None). `send(title, body)` raises on failure."""
    state = dict(state)
    if running:
        if state.get("alerted"):
            send("gateway back", "The chat gateway is running again.")
            msg = "recovery notice sent"
        else:
            msg = None
        return {"down_since": None, "alerted": False}, msg
    if state.get("down_since") is None:
        state["down_since"] = now
    down_for = now - state["down_since"]
    if not state.get("alerted") and down_for >= DOWN_AFTER:
        send("gateway DOWN", f"The chat gateway has not been running for {int(down_for // 60)} min.")
        state["alerted"] = True
        return state, f"down alert sent after {int(down_for)}s"
    return state, None


def main():
    label = os.environ.get("GATEWAY_LABEL", "").strip()
    if not label:
        print("gateway-watch: GATEWAY_LABEL is not set", file=sys.stderr)
        return 2
    try:
        keys = load_keys()
    except KeyFileError as exc:
        print(f"gateway-watch: {exc}", file=sys.stderr)
        return 2

    def send(title, body):
        status = notify(keys, title, body)
        print(f"gateway-watch: ntfy POST status {status}")

    state = load_state()
    try:
        new_state, msg = step(gateway_running(label), state, time.time(), send)
    except Exception as exc:  # state stays as-is -> retry next tick
        print(f"gateway-watch: send failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    save_state(new_state)
    print(f"gateway-watch: {label} {'running' if new_state['down_since'] is None else 'DOWN'}"
          + (f"; {msg}" if msg else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
