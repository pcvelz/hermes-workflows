# gateway-watch

Pushes a phone notification (ntfy) when the chat gateway's launchd job has not
been running for 10 minutes, and one more when it is back. Independent of the
gateway itself, so it still fires when the gateway cannot start.

## Architecture

launchd runs `watch.py` every 300 seconds and at load. It asks
`launchctl print gui/<uid>/<label>` whether the job is loaded with a pid. The
first tick that sees it down records the time; once it has been down for
`GATEWAY_DOWN_AFTER` seconds (default 600) it sends ONE alert for the outage.
When the job is running again after an alert, it sends ONE recovery notice.
State is a small JSON file; a failed send leaves it unchanged and retries on
the next tick. Server, topic and Keychain item reuse the kanban-ntfy-notifier
key set, so there are no new secrets.

## Key files

`keys/gateway-watch/{server,topic,keychain-account,keychain-service}` are the
same values as `keys/kanban-ntfy-notifier/*` (link them:
`ln -s ../kanban-ntfy-notifier/<name> keys/gateway-watch/<name>`).

## Files

| File | Role |
|------|------|
| `watch.py` | Stdlib checker: launchd state, state file, ntfy POST. |
| `README.md` | This file. |

Env: `GATEWAY_LABEL` (required), `GATEWAY_DOWN_AFTER`, `GATEWAY_WATCH_STATE`.

## Install

Add the `gateway-watch` entry from `services/services.yaml.example`, then:

```bash
python3 scripts/install-services.py --only gateway-watch
```

## Verify

Point it at a label that does not exist and read the job log under
`$HERMES_HOME/logs/`: it must show `DOWN; down alert sent` and
`ntfy POST status 200`.
