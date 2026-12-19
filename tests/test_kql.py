"""End-to-end check of the KQL against the local Kusto emulator (Kustainer), no Fabric needed.

    docker run -d --name kustainer -e ACCEPT_EULA=Y -m 4G -p 8080:8080 \
        -v "$PWD/data:/kustodata" mcr.microsoft.com/azuredataexplorer/kustainer-linux:latest
    python tests/test_kql.py

1. generates the events with the real sender (simulate_stream.py --local) from data/metropt_clean.csv
2. creates the MetroPT_Raw table and the functions from kql/*.kql
3. ingests the events up to the middle of the April 18 leak and checks CompressorStatus() says so
4. ingests the rest and checks LeakEpisodes() finds the same episodes as analysis/validate.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "analysis"))
from validate import FAILURES, episodes  # noqa: E402

URL = "http://localhost:8080"
DB = "NetDefaultDB"
SOURCE = ROOT / "data" / "metropt_clean.csv"  # from prepare_data.py
SPLIT = "2020-04-18 03:00"


def call(kind: str, csl: str) -> list[dict]:
    path = "/v1/rest/mgmt" if kind == "mgmt" else "/v2/rest/query"
    req = urllib.request.Request(URL + path, data=json.dumps({"db": DB, "csl": csl}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        body = json.load(urllib.request.urlopen(req, timeout=600))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{e.code}: {e.read().decode()[:2000]}\n--- for:\n{csl[:500]}") from None
    if kind == "mgmt":
        t = body["Tables"][0]
        cols = [c["ColumnName"] for c in t["Columns"]]
    else:
        t = next(f for f in body if f.get("FrameType") == "DataTable" and f.get("TableKind") == "PrimaryResult")
        cols = [c["ColumnName"] for c in t["Columns"]]
    return [dict(zip(cols, r)) for r in t["Rows"]]


def commands(path: Path) -> list[str]:
    """Split a .kql file into its control commands: each starts with '.' at column 0."""
    out, cur = [], []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("."):
            if cur:
                out.append("\n".join(cur))
            cur = [line]
        elif cur:
            cur.append(line)
    if cur:
        out.append("\n".join(cur))
    return [c.strip() for c in out]


def sender(out: Path, *args: str) -> None:
    subprocess.run([sys.executable, str(ROOT / "simulate_stream.py"), "--fichier", str(SOURCE), "--local",
                    "--sortie", str(out), *args], check=True)


def ingest(name: str) -> None:
    call("mgmt", f".ingest into table MetroPT_Raw (@'/kustodata/{name}') "
                 f"with (format='json', ingestionMappingReference='test_json')")


def main() -> None:
    data = ROOT / "data"
    first, second = data / "events_a.jsonl", data / "events_b.jsonl"
    print("generating events with the sender ...")
    sender(first, "--fin", SPLIT)
    sender(second, "--debut", SPLIT)

    for t in ["Telemetry", "MetroPT_Raw"]:
        call("mgmt", f".drop table {t} ifexists")
    for c in commands(ROOT / "kql" / "01_schema.kql"):
        call("mgmt", c)
    cols = [r["ColumnName"] for r in call("query", "MetroPT_Raw | getschema")]
    mapping = json.dumps([{"column": c, "path": f"$.{c}"} for c in cols])
    call("mgmt", f".create-or-alter table MetroPT_Raw ingestion json mapping 'test_json' '{mapping}'")
    for c in commands(ROOT / "kql" / "02_functions.kql"):
        call("mgmt", c)
    print("schema and functions created")

    ingest(first.name)
    n = call("query", "MetroPT_Raw | count")[0]["Count"]
    status = call("query", "CompressorStatus(staleAfter = 1d)")
    print(f"{n} rows up to {SPLIT}; status: {status}")
    assert status[0]["status"] == "AIR_LEAK_SUSPECTED", status
    assert call("query", "CompressorStatus(staleAfter = 1s)")[0]["status"] in ("STALE", "AIR_LEAK_SUSPECTED")

    ingest(second.name)
    n = call("query", "MetroPT_Raw | count")[0]["Count"]
    status = call("query", "CompressorStatus(staleAfter = 1d)")
    print(f"{n} rows in all; status at the end: {status[0]['status']} ({status[0]['loadedPct']}% loaded)")
    assert status[0]["status"] == "OK", status

    kql = pd.DataFrame(call("query", "LeakEpisodes(datetime(2020-01-01), datetime(2020-10-01)) | order by detectedAt asc"))
    kql["detectedAt"] = pd.to_datetime(kql.detectedAt).dt.tz_localize(None)
    df = pd.read_csv(SOURCE, usecols=["timestamp", "Motor_current"], parse_dates=["timestamp"])
    py = episodes(df)
    print(f"LeakEpisodes: {len(kql)} episodes in KQL, {len(py)} in pandas")
    merged = py.merge(kql, on="detectedAt", how="outer", indicator=True, suffixes=("_py", "_kql"))
    diff = merged[merged._merge != "both"]
    if len(diff):
        print(diff.to_string())
    assert len(diff) == 0, "KQL and pandas disagree"
    for a, _ in FAILURES:
        assert ((kql.detectedAt >= pd.Timestamp(a) - pd.Timedelta("2h")) &
                (kql.detectedAt <= pd.Timestamp(a) + pd.Timedelta("1h"))).any(), a
    tiles = (ROOT / "kql" / "03_dashboard.kql").read_text(encoding="utf-8").split("// --- ")[1:]
    for t in tiles:
        rows = call("query", "// " + t)
        assert rows, t.splitlines()[0]
        print(f"dashboard tile ok: {t.splitlines()[0][:60]} ({len(rows)} rows)")
    print("OK: KQL matches pandas, and all four documented failures are detected")


if __name__ == "__main__":
    main()
