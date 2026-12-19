# MetroPT-3: real-time supervision of a train's air compressor in Microsoft Fabric

The sensors of a metro train's air compressor (MetroPT-3, Porto, February to August 2020) are replayed as a live
stream into Fabric Real-Time Intelligence. Fabric stores them, a dashboard shows the compressor's state, and
Activator emails an alert when an air leak starts.

```
prepare_data.py ─► simulate_stream.py ─► Eventstream ─► Eventhouse (KQL) ─► Real-Time Dashboard, Power BI report
 clean + label       replay, N rows/s      es_metropt    eh_metropt
 the failures                                            table MetroPT_Raw  ─► NewLeakAlerts(), every minute
                                                         + KQL functions       ─► Activator ─► email
```

## The data

`data/MetroPT3(AirCompressor).csv`: 1.5 M rows, one about every **10 s**, with gaps when the train is parked.
Analog sensors: pressures `TP2`, `TP3`, `H1`, `DV_pressure`, `Reservoirs` (bar), `Oil_temperature` (°C),
`Motor_current` (A). Digital: `COMP`, `DV_eletric`, `Towers`, `MPG`, `LPS`, `Pressure_switch`, `Oil_level`,
`Caudal_impulses`. The maintenance reports document four air leaks:

| | failure (air leak) |
|---|---|
| 1 | 18 Apr 2020 00:00 – 23:59 |
| 2 | 29 May 23:30 – 30 May 06:00 |
| 3 | 5 Jun 10:00 – 7 Jun 14:30 |
| 4 | 15 Jul 14:30 – 19:00 |

`data/` stays out of git: put the CSV there.

## The detection

A leak keeps bleeding the reservoirs, so the compressor stays **loaded** (`Motor_current` > 5 A) almost without a
break, where it normally runs in short bursts. Around failure 1 (`analyse_seuils.py`), the share of the last 30
minutes spent loaded is 6.6 % (median) outside the failure and 100 % during it.

**Rule:** loaded at least **90 % of the last 30 minutes** (with at least 80 % of the samples present) → *Fuite d'air
probable* (`AIR_LEAK_SUSPECTED`), which sends the alert. From 70 %: *À surveiller* (`WATCH`), shown on the
dashboard only.

On the whole file (`python analysis/validate.py`):

| failure | detected | after |
|---|---|---|
| 18 Apr | yes | 45 min |
| 29 May | yes | 11 min |
| 5 Jun | yes | 15 min |
| 15 Jul | yes | 15 min (`WATCH` 34 min *before* it) |

Outside these, the rule fires on 11 episodes of an hour or more (12 Mar, 27–29 Mar, 12 Apr, 13 May, 19–20 May,
22–25 Jun…). Their sensors look like the documented leaks (H1 ≈ 0, TP2 ≈ 8 bar, hot oil), so they are probably
incidents that were never reported. It also fires on 14 short blips (under an hour, about two a month).

The KQL works in the data's own time (the newest `OriginalTimestamp`), so a replay at any speed behaves like live
data.

## Run it

Python 3.10+:

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
python prepare_data.py      # data/metropt_clean.csv + data/rapport_qualite.txt
python sample.py            # data/metropt_sample.csv: failure 1 ± 1 day
python analyse_seuils.py    # sensors during vs outside the failure, and the time loaded
```

### 1. Eventhouse and KQL

In the workspace's Eventhouse `eh_metropt`, open a KQL queryset and run each command of
[`kql/02_functions.kql`](kql/02_functions.kql) in order (cursor in the command, **Run**). They read the table
`MetroPT_Raw` that the Eventstream fills ([`kql/01_schema.kql`](kql/01_schema.kql) documents it). Functions:

| function | what it gives |
|---|---|
| `Telemetry` | `MetroPT_Raw` with real datetime columns; every other function reads it |
| `CompressorStatus()` | the state over the last 30 minutes, with a French label and message |
| `LeakEpisodes(start, end)` | every leak detected between two dates: start, end, duration, peak oil temperature |
| `NewLeakAlerts()` | one row per leak whose detection arrived in the last minute: what Activator watches |
| `RecentMinutes(span)` | per-minute averages for the charts |
| `HourlySummary()` | one row per hour: time loaded, oil, minutes under the leak rule, documented failure; feeds the Power BI report |

### 2. Eventstream

`es_metropt` has a custom endpoint source `src_python` and the Eventhouse destination, table `MetroPT_Raw`.
Select `src_python` → **SAS Key Authentication** → copy **Connection string-primary key** into `.env`
(copy `.env.example`; `.env` is never committed).

### 3. Send

```powershell
python simulate_stream.py                         # the sample, 20 rows/s
python simulate_stream.py --fichier data/metropt_clean.csv --debut "2020-07-15 14:10" --historique-heures 2 --vitesse 1
```

The second command sends the 2 hours before 14:10 on 15 July at once, then one row per second (10× faster than
the train). The status goes to *À surveiller* about a minute in and to *Fuite d'air probable* about 4 minutes in.
`--fin` stops at a given data time, `--local` writes the events to `data/test_stream.jsonl` instead of sending,
Ctrl+C stops.

The status follows the newest data time in the table: to see an alert again, replay a later failure than the
newest one already sent.

### 4. Alert (Activator)

In the queryset, run `NewLeakAlerts()`, then **Add alert**: run every **1 minute**, condition **on each event**,
action **Email** to yourself with the context columns `message`, `loadedPct`, `oilTemp` and the detection time.
Save it in `Activator_MetroPT`. Since `NewLeakAlerts()` returns a leak only in the run that first sees it, each leak
sends one email.

### 5. Dashboard

`dashboard/Dashboard_MetroPT.json` is the dashboard, read top to bottom:

1. **State:** the state in words, the time loaded (green, amber from 70 %, red from 90 %), the oil temperature,
   and the last reading;
2. **Why:** the same 6 hours in every chart: time loaded against the 90 % threshold, motor current against the
   5 A line, oil temperature, pressures;
3. **History:** the leaks detected so far; then the 100 latest raw readings.

To load it: `Dashboard_MetroPT` → **Manage** → **Replace with file**. `dashboard/original-Dashboard_MetroPT.json`
is the first version, kept to restore it the same way. `python dashboard/build_dashboard.py` rebuilds the file
from the original and [`kql/03_dashboard.kql`](kql/03_dashboard.kql).

| before | during the 15 July leak |
|---|---|
| ![](docs/screenshots/dashboard-before.jpg) | ![](docs/screenshots/dashboard-leak.jpg) |

![](docs/screenshots/dashboard-history.jpg)

### 6. Power BI report

The dashboard shows the state now; the report `Rapport_MetroPT` looks back over everything streamed so far. It
was made from the queryset: run `HourlySummary()`, then **Power BI report**, and saved to the workspace (DirectQuery,
so it follows the table as data arrives).

- **Minutes en fuite d'air probable, par jour**: how much of each day was under the leak rule;
- a table, one row per day and documented failure: leak minutes, average time loaded, peak oil temperature. It shows
  the detections against the maintenance reports, including a leak that runs past a documented failure's end
  (19 April).

![](docs/screenshots/powerbi-report.jpg)

The alert in Activator, and its single activation for the 15 July leak:

| | |
|---|---|
| ![](docs/screenshots/alert-rule.jpg) | ![](docs/screenshots/alert-one-activation.jpg) |

## Testing without Fabric

The Kusto emulator runs the same KQL locally (Docker, about 4 GB of memory). The tests send the events produced by
`simulate_stream.py --local` through the same functions and compare with `analysis/validate.py`:

```powershell
docker run -d --name kustainer -e ACCEPT_EULA=Y -m 4G -p 8080:8080 -v "${PWD}\data:/kustodata" mcr.microsoft.com/azuredataexplorer/kustainer-linux:latest
python tests\test_kql.py      # status during and after the April leak, 31 episodes = pandas, every dashboard tile
python tests\test_alert.py    # 15 July in 10-minute batches: exactly one alert, at 14:45
```

## Files

| | |
|---|---|
| `prepare_data.py` | Cleans the CSV and marks the failure periods (`is_failure`, `failure_id`), leaving them untouched |
| `sample.py` | Cuts one failure ± 1 day |
| `analyse_seuils.py` | Sensors during vs outside the failure, and the time loaded |
| `simulate_stream.py` | Replays a CSV into the Eventstream, or into a file with `--local` |
| `kql/` | Table, functions, dashboard queries |
| `dashboard/` | The dashboard file, the original, and the script that builds one from the other |
| `analysis/validate.py` | The rule in pandas, scored against the four failures |
| `tests/` | The emulator tests |

## Source

Veloso, Ribeiro, Gama, Pereira. *The MetroPT dataset for predictive maintenance*, Scientific Data 9, 764 (2022);
Davari et al., *MetroPT-3 Dataset*, UCI Machine Learning Repository (2023).
