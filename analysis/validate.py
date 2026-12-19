"""Check the air-leak rule against the four failures documented for MetroPT-3.

Same logic as kql/02_functions.kql (LeakEpisodes), in pandas, on the whole file:

    python analysis/validate.py [data/metropt_clean.csv]

Failure periods (the same as PANNES in prepare_data.py) from the dataset's maintenance reports (Veloso et al., "The MetroPT dataset
for predictive maintenance", Scientific Data, 2022).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

FAILURES = [
    ("2020-04-18 00:00", "2020-04-18 23:59"),
    ("2020-05-29 23:30", "2020-05-30 06:00"),
    ("2020-06-05 10:00", "2020-06-07 14:30"),
    ("2020-07-15 14:30", "2020-07-15 19:00"),
]
DEFAULT = Path(__file__).resolve().parent.parent / "data" / "metropt_clean.csv"  # from prepare_data.py


def episodes(df: pd.DataFrame, window=30, threshold=0.9, merge_gap="30min") -> pd.DataFrame:
    s = df.set_index("timestamp")
    m = pd.DataFrame({"n": s.Motor_current.resample("1min").count(),
                      "loaded": (s.Motor_current > 5).resample("1min").sum()})
    w = m.rolling(window, min_periods=1).sum()  # trailing, per minute bin, like series_fir
    hit = (w.n >= 0.8 * window * 6) & (w.loaded / w.n >= threshold)
    t = hit[hit].index.to_series()
    ep = (t.diff() > pd.Timedelta(merge_gap)).cumsum()
    e = t.groupby(ep).agg(detectedAt="min", lastAlarm="max").reset_index(drop=True)
    e["hours"] = ((e.lastAlarm - e.detectedAt).dt.total_seconds() / 3600).round(2)
    return e


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    df = (pd.read_parquet(path) if path.suffix == ".parquet"
          else pd.read_csv(path, usecols=["timestamp", "Motor_current"], parse_dates=["timestamp"]))
    pd.set_option("display.width", 200)

    for name, threshold in [("AIR_LEAK_SUSPECTED (>= 90%)", 0.9), ("WATCH (>= 70%)", 0.7)]:
        e = episodes(df, threshold=threshold)
        e["documented"] = ""
        rows = []
        for a, b in FAILURES:
            a, b = pd.Timestamp(a), pd.Timestamp(b)
            hit = e[(e.lastAlarm >= a - pd.Timedelta("2h")) & (e.detectedAt <= b)]
            e.loc[hit.index, "documented"] = f"failure {a:%m-%d}"
            delay = (hit.detectedAt.min() - a).total_seconds() / 60 if len(hit) else None
            rows.append({"failure": f"{a} .. {b}", "detected": bool(len(hit)), "delay_min": delay})
        print(f"\n=== {name}: {len(e)} episodes")
        print(pd.DataFrame(rows).to_string(index=False))
        other = e[e.documented == ""]
        print(f"\nEpisodes outside documented failures: {len(other)}"
              f" ({(other.hours >= 1).sum()} lasting 1 h or more)")
        print(other.to_string(index=False))


if __name__ == "__main__":
    main()
