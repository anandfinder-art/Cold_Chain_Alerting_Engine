# Cold-Chain Alerting Engine — Nimbus Freight

A runnable Python implementation for the supplied synthetic dataset. It filters brief high-temperature blips, sorts the intentionally out-of-order T-05 readings, breaks episodes across material sensor gaps, and emits one alert per sustained episode.

## Requirements

- Python 3.10+
- No third-party packages required

## Run

From this directory (`starter_kit/`):

```bash
python alert_engine.py
```

Configure the rules or input file:

```bash
python alert_engine.py --input data/sensor_readings.json
python alert_engine.py --threshold 8 --duration-minutes 15 --max-gap-minutes 7
python alert_engine.py --json
```

Run tests:

```bash
python -m unittest discover -s tests -v
```

## Default rules

- High temperature: strictly `> 8.0°C` (exactly 8.0°C is normal).
- Sustained duration: at least 15 minutes between the first and last violating event timestamps.
- Expected cadence: 5 minutes.
- Continuity gap: gaps greater than 7 minutes break an episode.
- Recovery: the first subsequent valid reading at or below 8.0°C closes an episode.
- No repeated alerts: one output alert per qualifying episode.
- Event order: sorted by `timestamp` per truck before detection.
- Deduplication: `(truck_id, timestamp)` because the seed data has no unique event ID.
- A gap does not count as continued high temperature or as recovery.

These are illustrative assumptions for this exercise, not cargo-specific safety limits.

## Expected result on the seed data

The default rules identify sustained high-temperature episodes for **T-01** and **T-05**. T-02 and T-04 have brief excursions that do not meet the sustained-duration rule; T-03 remains within the threshold. T-05 is sorted by event timestamp before processing.

## Files

- `alert_engine.py` — working implementation and CLI.
- `alert_utils.py` — original optional starter utility retained for comparison.
- `data/sensor_readings.json` — supplied seed data.
- `tests/test_alert_engine.py` — automated tests.
- `SOLUTION_DESIGN.md` — assumptions, data model, CASE logic, resolution, trade-offs and next steps.

## Known limitations

- The seed data does not include ingestion timestamps, event IDs, sequence numbers, sensor IDs or product-specific thresholds.
- The batch engine can reorder the full input; it does not implement production streaming watermarks.
- It emits alert episode records but does not send notifications or persist state to a database.
- Product-specific thresholds, calibration checks, sensor health, escalation, acknowledgement and operator workflows are future work.


## Detailed design documentation

See `docs/Cold_Chain_Alerting_Engine_Data_Model.docx` for the full documented data model, business assumptions, CASE statements, alert lifecycle, resolution method, duplicate handling, out-of-order events, sensor-gap rules, decision matrix, and Databricks Medallion design.

The current Python prototype uses these defaults:
- High-temperature threshold: strictly greater than 8.0°C.
- Minimum sustained duration: 15 minutes between first and last violating event timestamps.
- Expected sensor cadence: 5 minutes.
- A gap greater than 7 minutes breaks episode continuity.
- A valid reading at or below 8.0°C resolves an active episode.
- Readings are sorted by event timestamp; duplicate `(truck_id, timestamp)` readings are removed.

These are case-study assumptions, not product-specific safety limits. The detailed Word document identifies production extensions and limitations.
