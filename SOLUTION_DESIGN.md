# Solution Design — Nimbus Freight Cold-Chain Alerting Engine

## Problem statement

Nimbus Freight needs a low-noise alerting process that identifies sustained high-temperature conditions by truck. Individual readings above a threshold are not sufficient: brief excursions should be suppressed, repeated readings from one continuous incident should create one alert, and missing/out-of-order data must not be mistaken for normal operating conditions.

## V1 assumptions

These are illustrative operational defaults for the exercise, not pharmaceutical compliance guidance. Product-specific limits should ultimately come from cargo/customer requirements.

| Decision | V1 choice | Rationale |
|---|---|---|
| High-temperature threshold | Strictly greater than 8°C | Simple, explicit initial rule |
| Sustained duration | At least 15 minutes between first and last violating event timestamps | Filters a single spike and short excursions |
| Expected reading cadence | 5 minutes | Matches seed data |
| Maximum gap within an episode | 7 minutes | Allows minor timestamp jitter; a missed expected reading breaks continuity |
| Recovery | Valid reading at or below 8°C | A missing reading is not proof of recovery |
| Duplicate identity | `(truck_id, timestamp)` | Seed data has no event ID or sequence number |
| Event order | `timestamp` is event time; sort before evaluation | T-05 readings are deliberately out of order |
| Re-alerting | One output alert per alertable episode | Continued violating readings do not create one alert each |
| Gap handling | Break episode continuity and mark qualifying episode `DATA_GAP` | Do not infer unobserved temperatures |

## Approach

1. Load and validate the JSON readings.
2. Deduplicate by truck and event timestamp, retaining the first source occurrence.
3. Sort readings by truck and event time.
4. Classify a reading as HIGH only when `temperature_c > 8.0`; exactly 8.0°C is normal.
5. Group consecutive high readings into candidate episodes. A gap greater than 7 minutes breaks continuity.
6. Calculate duration from actual timestamps, not row count multiplied by a fixed interval.
7. Emit one alert only if an episode spans at least 15 minutes.
8. Resolve an alert only when a normal reading follows it. If continuity is broken by a gap, mark `DATA_GAP`; if input ends during a qualifying episode, mark `OPEN`.
9. Print a human-readable report or JSON output.

## Data model

### `DIM_TRUCK`
`truck_id` (PK), `truck_number`, `reefer_model`, `expected_sensor_interval_sec`, `status`, `effective_from`, `effective_to`, `is_active`.

### `DIM_SENSOR`
`sensor_id` (PK), `sensor_serial_number`, `sensor_type`, `truck_id` (FK), `installation_date`, `calibration_date`, `calibration_due_date`, `status`.

### `DIM_ALERT_RULE`
`rule_id` (PK), `rule_code`, `threshold_operator`, `threshold_value`, `sustained_duration_sec`, `allowed_gap_sec`, `allowed_lateness_sec`, `severity`, `effective_from`, `effective_to`, `is_active`.

### `FACT_SENSOR_EVENT`
`event_id` (or source event key), `truck_id` (FK), `sensor_id` (FK), `event_time`, `ingestion_time`, `temperature_c`, `humidity_pct`, `sequence_no`, `is_duplicate`, `is_late`, `gap_seconds`, `temperature_status`, `data_quality_status`. Keep raw readings for audit; normalized readings feed detection.

### `FACT_ALERT`
`alert_id` (PK), `truck_id` (FK), `rule_id` (FK), `episode_key`, `alert_type`, `severity`, `start_event_time`, `last_violation_time`, `resolved_event_time`, `duration_seconds`, `threshold_value`, `peak_temperature`, `status`, `resolution_reason`, `created_timestamp`, `updated_timestamp`, `resolved_timestamp`.

### `FACT_ALERT_ACTION`
`action_id` (PK), `alert_id` (FK), `action_type` (NOTIFY/ACKNOWLEDGE/ESCALATE/RESOLVE), `channel`, `recipient`, `notification_time`, `delivery_status`, `acknowledged_by`, `acknowledged_time`, `resolution_comment`.

The working implementation represents alert rows as dictionaries to keep this take-home appropriately scoped. A database-backed deployment would persist these concepts separately and upsert by an idempotent episode key.

## Documented CASE logic

### Temperature classification

```sql
CASE
  WHEN temperature_c IS NULL THEN 'UNKNOWN'
  WHEN temperature_c > 8.0 THEN 'HIGH'
  ELSE 'NORMAL'
END AS temperature_status
```

### Alert eligibility (after episode duration is calculated)

```sql
CASE
  WHEN data_quality_status IN ('INVALID', 'DUPLICATE') THEN 'NO_ALERT'
  WHEN temperature_status = 'HIGH'
       AND sustained_duration_seconds >= 900 THEN 'HIGH_TEMPERATURE_ALERT'
  ELSE 'NO_ALERT'
END AS alert_decision
```

### Resolution

```sql
CASE
  WHEN active_alert = TRUE AND temperature_c <= 8.0
    THEN 'RESOLVED'
  WHEN active_alert = TRUE AND data_gap_detected = TRUE
    THEN 'DATA_GAP'
  WHEN active_alert = TRUE
    THEN 'OPEN'
  ELSE 'NO_ACTIVE_ALERT'
END AS alert_status
```

## Trade-offs and limitations

- A fixed 8°C threshold is not appropriate for every cargo type. Production should resolve thresholds by shipment/product/customer and effective time.
- A single sensor's readings are treated as representative of the truck. Calibration drift, door-open events, reefer telemetry and multiple sensors are out of scope for V1.
- This batch solution can reorder all supplied readings. It does not implement distributed streaming state, event-time watermarks, or corrections to alerts already emitted.
- The 7-minute gap cutoff is conservative and should be tuned using real device cadence and connectivity patterns.
- A production alert writer needs idempotent persistence, notification retries, acknowledgement/escalation policies, observability, and replay/backfill controls.

## What I would do next

1. Confirm cargo-specific limits and allowable excursion durations with Quality and Operations.
2. Add production metadata (event IDs, sensor IDs, ingestion timestamps and sequence numbers).
3. Persist alert state with an idempotent key and use an event-time streaming processor.
4. Add sensor-health alerts separately from cargo-temperature alerts.
5. Measure alert precision, time-to-detect, duplicate notification rate, and false-negative risk on historical data.
