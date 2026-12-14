import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib import error, request

from uestc_energy.storage import config, log as log_mod
from uestc_energy.storage.history import HistoryStore
from uestc_energy.web.server import AppRuntime, WebServer


class WebApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp_dir = Path(self._tmp.name)
        self._app_dir_patch = patch("uestc_energy.storage.config.app_dir", return_value=tmp_dir)
        self._app_dir_patch.start()

        self.history_store = HistoryStore(path=tmp_dir / "data" / "history.db")
        self.runtime = AppRuntime(
            cfg=config.DEFAULT,
            state_store=config.StateStore(initial={}, path=tmp_dir / "data" / "state.json"),
            history_store=self.history_store,
        )
        self.server = WebServer(self.runtime, host="127.0.0.1", port=0)
        self.server.start()
        self.base = f"http://127.0.0.1:{self.server.port}"

    def tearDown(self):
        self.server.stop()
        self.runtime.close()
        log_mod.reset_logging()
        self._app_dir_patch.stop()
        self._tmp.cleanup()

    def _req(self, path, method="GET", body=None, with_token=True):
        headers = {}
        if with_token:
            headers["X-Session-Token"] = self.server.token
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        req = request.Request(self.base + path, data=data, headers=headers, method=method)
        with request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_rejects_requests_without_token(self):
        with self.assertRaises(error.HTTPError) as ctx:
            self._req("/api/bootstrap", with_token=False)
        self.assertEqual(ctx.exception.code, 403)
        ctx.exception.close()

    def test_index_html_requires_token_and_injects_session_token(self):
        with self.assertRaises(error.HTTPError) as ctx:
            request.urlopen(self.base + "/", timeout=5)
        self.assertEqual(ctx.exception.code, 403)
        ctx.exception.close()

        with request.urlopen(self.server.url, timeout=5) as resp:
            html = resp.read().decode("utf-8")
        self.assertIn(f'window.__APP_TOKEN__ = "{self.server.token}";', html)
        self.assertNotIn("__SESSION_TOKEN__", html)
        self.assertIn("UESTC 电费监控", html)

    def test_user_crud_and_secret_preservation(self):
        status, data = self._req("/api/users", method="POST", body={
            "name": "测试宿舍",
            "username": "20230009",
            "password": "top-secret-password",
            "thresholdYuan": "15",
        })
        self.assertEqual(status, 200)
        users = data["config"]["users"]
        self.assertEqual(len(users), 1)
        self.assertTrue(users[0]["hasPassword"])
        self.assertNotIn("password", users[0])

        # 编辑用户时留空密码应保留原密码
        status, data = self._req("/api/users/0", method="PUT", body={
            "name": "改名宿舍",
            "username": "20230009",
            "password": "",
            "thresholdYuan": "20",
        })
        self.assertEqual(status, 200)
        self.assertEqual(data["config"]["users"][0]["name"], "改名宿舍")
        self.assertEqual(self.runtime.get_cfg()["users"][0]["password"], "top-secret-password")

        # 删除用户
        status, data = self._req("/api/users/0", method="DELETE")
        self.assertEqual(status, 200)
        self.assertEqual(data["config"]["users"], [])

    def test_settings_update_persists(self):
        status, data = self._req("/api/settings", method="PUT", body={
            "intervalMinutes": 45,
            "thresholdYuan": 12.5,
            "repeatNotifyHours": 8,
            "channelTags": "serverchan, qqmail",
        })
        self.assertEqual(status, 200)
        cfg = data["config"]
        self.assertEqual(cfg["intervalMinutes"], 45.0)
        self.assertEqual(cfg["thresholdYuan"], 12.5)
        self.assertEqual(cfg["channelTags"], ["serverchan", "qqmail"])

    def test_static_assets_and_history_endpoints(self):
        with request.urlopen(self.base + "/static/styles.css", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("--primary", resp.read().decode("utf-8"))

        with request.urlopen(self.base + "/static/charts.js", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("renderTrendChart", resp.read().decode("utf-8"))

        self.history_store.record("20260001", 50.0, 100.0, "A-101", "M1", ts=1_700_000_000)
        self.history_store.record("20260001", 44.0, 88.0, "A-101", "M1", ts=1_700_086_400)

        status, hist = self._req("/api/history?username=20260001&range=all")
        self.assertEqual(status, 200)
        self.assertEqual(len(hist["points"]), 2)
        self.assertEqual(hist["summary"]["avgDailyYuan"], 6.0)

        req = request.Request(
            f"{self.base}/api/history/export?username=20260001&range=all&token={self.server.token}"
        )
        with request.urlopen(req, timeout=5) as resp:
            csv_text = resp.read().decode("utf-8-sig")
        self.assertIn("余额(元)", csv_text)
        self.assertIn("44.00", csv_text)


if __name__ == "__main__":
    unittest.main()
