"""Batch cold-chain alert engine for Nimbus Freight's starter dataset."""
from __future__ import annotations
import argparse, json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

DEFAULT_THRESHOLD_C = 8.0
DEFAULT_DURATION_MINUTES = 15
DEFAULT_MAX_GAP_MINUTES = 7


def parse_timestamp(value):
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def load_readings(path):
    with open(path, encoding="utf-8") as stream:
        data = json.load(stream)
    readings = data.get("readings", [])
    if not isinstance(readings, list):
        raise ValueError("JSON field 'readings' must be a list")
    return readings


def classify_temperature(temperature, threshold_c=DEFAULT_THRESHOLD_C):
    """Equivalent to CASE WHEN temp IS NULL THEN UNKNOWN WHEN temp > threshold THEN HIGH ELSE NORMAL."""
    if temperature is None:
        return "UNKNOWN"
    return "HIGH" if float(temperature) > threshold_c else "NORMAL"


def normalize_readings(readings):
    """Validate, deduplicate and sort by truck + event timestamp (not source order)."""
    valid, seen = [], set()
    stats = {"input": len(readings), "invalid": 0, "duplicates": 0, "accepted": 0}
    for index, raw in enumerate(readings):
        try:
            truck = str(raw["truck_id"]).strip()
            event_time = parse_timestamp(raw["timestamp"])
            temperature = float(raw["temperature_c"])
            if not truck or temperature != temperature:
                raise ValueError("invalid truck or NaN temperature")
        except (KeyError, TypeError, ValueError, OverflowError):
            stats["invalid"] += 1
            continue
        # Seed data has no event ID/sequence number, so use truck + timestamp as key.
        key = (truck, event_time)
        if key in seen:
            stats["duplicates"] += 1
            continue
        seen.add(key)
        row = dict(raw)
        row["_event_time"], row["_temperature"], row["_source_index"] = event_time, temperature, index
        valid.append(row)
    valid.sort(key=lambda row: (row["truck_id"], row["_event_time"], row["_source_index"]))
    stats["accepted"] = len(valid)
    return valid, stats


def detect_episodes(readings, threshold_c=DEFAULT_THRESHOLD_C,
                    min_duration_minutes=DEFAULT_DURATION_MINUTES,
                    max_gap_minutes=DEFAULT_MAX_GAP_MINUTES):
    """Return alertable sustained episodes and summary statistics.

    Duration uses real event timestamps. A >max_gap interval breaks continuity;
    missing readings are never assumed to have been high or normal.
    """
    if min_duration_minutes < 0 or max_gap_minutes <= 0:
        raise ValueError("duration must be >= 0 and max gap must be > 0")
    rows, stats = normalize_readings(readings)
    by_truck = defaultdict(list)
    for row in rows:
        by_truck[row["truck_id"]].append(row)
    stats.update({"trucks_evaluated": len(by_truck), "episodes_seen": 0,
                  "episodes_suppressed_short": 0, "episodes_broken_by_gap": 0, "alerts": 0})
    alerts = []

    def finalize(truck, episode, close_reason, closed_at):
        if not episode:
            return
        stats["episodes_seen"] += 1
        start, last = episode[0]["_event_time"], episode[-1]["_event_time"]
        duration = (last - start).total_seconds() / 60
        if duration < min_duration_minutes:
            stats["episodes_suppressed_short"] += 1
            return
        if close_reason == "DATA_GAP":
            stats["episodes_broken_by_gap"] += 1
        status = {"RECOVERED": "RESOLVED", "DATA_GAP": "DATA_GAP", "END_OF_DATA": "OPEN"}[close_reason]
        alerts.append({
            "alert_id": f"CC-{truck}-{start.strftime('%Y%m%dT%H%M%S')}",
            "truck_id": truck, "alert_type": "HIGH_TEMPERATURE", "severity": "HIGH",
            "threshold_c": threshold_c, "start_time": start.isoformat(),
            "last_violation_time": last.isoformat(),
            "closed_at": closed_at.isoformat() if closed_at else None,
            "duration_minutes": round(duration, 2),
            "peak_temperature_c": round(max(r["_temperature"] for r in episode), 2),
            "violation_readings": len(episode), "status": status,
            "resolution_reason": {"RECOVERED": "TEMPERATURE_RECOVERED",
                                   "DATA_GAP": "SENSOR_DATA_GAP", "END_OF_DATA": None}[close_reason],
            "reason": f"Temperature exceeded {threshold_c:.1f}°C for {duration:.0f} minutes across {len(episode)} readings."
        })

    for truck, truck_rows in by_truck.items():
        episode, previous = [], None
        for row in truck_rows:
            time, temp = row["_event_time"], row["_temperature"]
            if previous is not None:
                gap = (time - previous["_event_time"]).total_seconds() / 60
                if gap > max_gap_minutes:
                    finalize(truck, episode, "DATA_GAP", time)
                    episode = []
                    if temp > threshold_c:
                        episode = [row]
                    previous = row
                    continue
            if temp > threshold_c:
                episode.append(row)
            else:
                finalize(truck, episode, "RECOVERED", time)
                episode = []
            previous = row
        finalize(truck, episode, "END_OF_DATA", None)

    alerts.sort(key=lambda alert: (alert["start_time"], alert["truck_id"]))
    stats["alerts"] = len(alerts)
    return alerts, stats


def evaluate_file(path, threshold_c=DEFAULT_THRESHOLD_C,
                  min_duration_minutes=DEFAULT_DURATION_MINUTES,
                  max_gap_minutes=DEFAULT_MAX_GAP_MINUTES):
    alerts, summary = detect_episodes(load_readings(path), threshold_c,
                                      min_duration_minutes, max_gap_minutes)
    return {"configuration": {"threshold_c": threshold_c,
            "min_duration_minutes": min_duration_minutes,
            "max_gap_minutes": max_gap_minutes, "expected_interval_minutes": 5},
            "summary": summary, "alerts": alerts}


def main():
    parser = argparse.ArgumentParser(description="Detect sustained high-temperature episodes.")
    parser.add_argument("--input", default="data/sensor_readings.json")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD_C)
    parser.add_argument("--duration-minutes", type=int, default=DEFAULT_DURATION_MINUTES)
    parser.add_argument("--max-gap-minutes", type=int, default=DEFAULT_MAX_GAP_MINUTES)
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    args = parser.parse_args()
    result = evaluate_file(args.input, args.threshold, args.duration_minutes, args.max_gap_minutes)
    if args.json:
        print(json.dumps(result, indent=2))
        return
    s = result["summary"]
    print("COLD-CHAIN ALERTING ENGINE\n" + "=" * 64)
    print(f"Rules: temperature > {args.threshold:.1f}°C for >= {args.duration_minutes} min; gap cutoff {args.max_gap_minutes} min")
    print(f"Readings: {s['input']} input | {s['accepted']} accepted | {s['duplicates']} duplicates | {s['invalid']} invalid")
    print(f"Trucks: {s['trucks_evaluated']} | Alerts: {s['alerts']} | Short episodes suppressed: {s['episodes_suppressed_short']}\n")
    if not result["alerts"]:
        print("No alertable sustained temperature episodes found.")
    for a in result["alerts"]:
        print(f"[{a['severity']}] {a['alert_id']} | Truck {a['truck_id']} | {a['status']}")
        print(f"  Start: {a['start_time']} | Last high reading: {a['last_violation_time']}")
        print(f"  Duration: {a['duration_minutes']:.0f} min | Peak: {a['peak_temperature_c']:.1f}°C")
        print(f"  Why: {a['reason']}")
        if a["resolution_reason"]:
            print(f"  Resolution: {a['resolution_reason']}")
        print()

if __name__ == "__main__":
    main()
