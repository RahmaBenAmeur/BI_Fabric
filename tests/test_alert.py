"""NewLeakAlerts() must give exactly one row per leak, in the run that ingests its detection.

Replays 15 July 2020, 12:00 to 17:00, into the emulator in 10-minute chunks of data and calls
NewLeakAlerts() after each chunk, like Activator calling it after each batch. Expects a single
alert, for the chunk holding 14:45 (the detection minute found by analysis/validate.py).
Run tests/test_kql.py first (it creates the table, its test mapping and the functions).
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_kql import SOURCE, call, commands  # noqa: E402

out = ROOT / "data" / "events_jul15.jsonl"
subprocess.run([sys.executable, str(ROOT / "simulate_stream.py"), "--fichier", str(SOURCE), "--local",
                "--debut", "2020-07-15 12:00", "--fin", "2020-07-15 17:00", "--sortie", str(out)],
               check=True, capture_output=True)
events = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]

call("mgmt", ".clear table MetroPT_Raw data")
for c in commands(ROOT / "kql" / "02_functions.kql"):
    call("mgmt", c)

alerts = []
chunk = []
for e in events + [None]:
    if e is not None and (not chunk or e["OriginalTimestamp"][:15] == chunk[0]["OriginalTimestamp"][:15]):
        chunk.append(e)  # same 10 minutes of data ([:15] = "YYYY-MM-DD HH:M")
        continue
    time.sleep(3.5)  # past the previous chunk's lookback, as Activator's runs are a minute apart
    body = "\n".join(json.dumps(x) for x in chunk)
    call("mgmt", f".ingest inline into table MetroPT_Raw with (format='json', ingestionMappingReference='test_json') <|\n{body}")
    rows = call("query", "NewLeakAlerts(lookback = 3s)")
    label = chunk[0]["OriginalTimestamp"][:16]
    if rows:
        print(f"chunk {label}: ALERT {rows}")
        alerts.append((label, rows))
    else:
        print(f"chunk {label}: -")
    chunk = [e] if e is not None else []

assert len(alerts) == 1, alerts
assert alerts[0][0].startswith("2020-07-15 14:4"), alerts
print("OK: one alert, for the chunk that holds the detection")
