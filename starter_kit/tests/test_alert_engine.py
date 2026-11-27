import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from alert_engine import classify_temperature, detect_episodes


def r(truck, minute, temp):
    base = datetime(2026, 7, 20, 8, 0)
    return {"truck_id": truck, "timestamp": (base + timedelta(minutes=minute)).isoformat(), "temperature_c": temp, "humidity_pct": 50}

class AlertEngineTests(unittest.TestCase):
    def test_case_classification(self):
        self.assertEqual(classify_temperature(None), "UNKNOWN")
        self.assertEqual(classify_temperature(8), "NORMAL")
        self.assertEqual(classify_temperature(8.01), "HIGH")

    def test_short_blip_suppressed(self):
        alerts, stats = detect_episodes([r("T1", 0, 6), r("T1", 5, 9), r("T1", 10, 9.5), r("T1", 15, 7)])
        self.assertEqual(alerts, [])
        self.assertEqual(stats["episodes_suppressed_short"], 1)

    def test_sustained_episode_one_alert_and_resolves(self):
        alerts, _ = detect_episodes([r("T1", 0, 6), r("T1", 5, 9), r("T1", 10, 9.5), r("T1", 15, 9.1), r("T1", 20, 9.2), r("T1", 25, 7)])
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["duration_minutes"], 15)
        self.assertEqual(alerts[0]["status"], "RESOLVED")
        self.assertEqual(alerts[0]["resolution_reason"], "TEMPERATURE_RECOVERED")

    def test_out_of_order_events_sorted(self):
        alerts, _ = detect_episodes([r("T1", 20, 9), r("T1", 5, 9), r("T1", 10, 9), r("T1", 15, 9)])
        self.assertEqual(len(alerts), 1)
        self.assertTrue(alerts[0]["start_time"].endswith("08:05:00"))

    def test_gap_breaks_continuity(self):
        alerts, stats = detect_episodes([r("T1", 0, 9), r("T1", 5, 9), r("T1", 20, 9), r("T1", 25, 9)])
        self.assertEqual(alerts, [])
        self.assertEqual(stats["episodes_suppressed_short"], 2)

    def test_duplicate_removed(self):
        first = r("T1", 0, 9)
        alerts, stats = detect_episodes([first, dict(first), r("T1", 5, 9), r("T1", 10, 9), r("T1", 15, 9)])
        self.assertEqual(stats["duplicates"], 1)
        self.assertEqual(len(alerts), 1)

    def test_seed_alerts_t01_and_t05(self):
        path = Path(__file__).resolve().parents[1] / "data" / "sensor_readings.json"
        readings = json.loads(path.read_text(encoding="utf-8"))["readings"]
        alerts, _ = detect_episodes(readings)
        self.assertEqual({a["truck_id"] for a in alerts}, {"T-01", "T-05"})

if __name__ == "__main__":
    unittest.main()
