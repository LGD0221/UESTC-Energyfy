import tempfile
import unittest
from pathlib import Path

from uestc_energy.storage import config
from uestc_energy.storage.history import HistoryStore


class HistoryAndMigrationTests(unittest.TestCase):
    def test_history_excludes_recharge_jump_and_estimates_days(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = HistoryStore(path=Path(tmp) / "history.db")
            day = 86400
            t0 = 1_700_000_000
            # Day 1: 30 -> 24 (spent 6 yuan, 12 kWh)
            store.record("u1", 30.0, 60.0, "A-1", "M1", ts=t0)
            store.record("u1", 24.0, 48.0, "A-1", "M1", ts=t0 + day)
            # Recharge jump: 24 -> 124 (+100 yuan, +200 kWh)
            store.record("u1", 124.0, 248.0, "A-1", "M1", ts=t0 + day + 3600)
            # Day 2: 124 -> 118 (spent 6 yuan, 12 kWh over 1 day)
            store.record("u1", 118.0, 236.0, "A-1", "M1", ts=t0 + 2 * day + 3600)

            result = store.analyze("u1", threshold_yuan=10.0, range_key="7d", now=t0 + 2 * day + 7200)
            summary = result["summary"]
            self.assertEqual(len(result["recharges"]), 1)
            self.assertEqual(result["recharges"][0]["deltaYuan"], 100.0)
            self.assertEqual(summary["avgDailyYuan"], 6.0)
            self.assertEqual(summary["avgDailyKwh"], 12.0)
            # 118 / 6 = 19.7 days; (118 - 10) / 6 = 18.0 days
            self.assertEqual(summary["estimatedDaysLeft"], 19.7)
            self.assertEqual(summary["daysToThreshold"], 18.0)

    def test_migrate_legacy_files_moves_runtime_files_into_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.json").write_text("{}", encoding="utf-8")
            (root / "state.json").write_text('{"lastCheckAt": 1}', encoding="utf-8")
            (root / "app.log").write_text("hello", encoding="utf-8")
            (root / "startup.log").write_text("boot", encoding="utf-8")

            moved = config.migrate_legacy_files(root)
            self.assertEqual(set(moved), {"state.json", "app.log", "startup.log"})
            # config.json 保留在根目录
            self.assertTrue((root / "config.json").exists())
            self.assertFalse((root / "state.json").exists())
            self.assertTrue((root / "data" / "state.json").exists())
            self.assertTrue((root / "data" / "logs" / "app.log").exists())
            self.assertTrue((root / "data" / "logs" / "startup.log").exists())


if __name__ == "__main__":
    unittest.main()
