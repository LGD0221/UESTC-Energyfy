import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib import request

from uestc_energy.runtime import dev_reload
from uestc_energy.storage import config, log as log_mod
from uestc_energy.web.server import AppRuntime, WebServer


class DevReloadTests(unittest.TestCase):
    def test_detect_changes_for_added_modified_and_deleted_files(self):
        before = {"a.py": 100, "b.py": 200}
        after = {"a.py": 100, "b.py": 201, "c.py": 300}
        self.assertEqual(dev_reload.detect_changes(before, after), ["b.py", "c.py"])

        after2 = {"a.py": 100}
        self.assertEqual(dev_reload.detect_changes(before, after2), ["b.py"])

    def test_dev_server_fixed_token_and_sse_hello_boot_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            with patch("uestc_energy.storage.config.app_dir", return_value=tmp_dir):
                rt = AppRuntime(
                    cfg=config.DEFAULT,
                    state_store=config.StateStore(initial={}, path=tmp_dir / "state.json"),
                )
                server = WebServer(rt, host="127.0.0.1", port=0, token="fixed-dev-token", dev_mode=True)
                server.start()
                try:
                    self.assertEqual(server.token, "fixed-dev-token")
                    req = request.Request(
                        f"http://127.0.0.1:{server.port}/api/events?token=fixed-dev-token"
                    )
                    with request.urlopen(req, timeout=5) as resp:
                        first_event = resp.readline().decode("utf-8").strip()
                        first_data = resp.readline().decode("utf-8").strip()
                    self.assertEqual(first_event, "event: hello")
                    self.assertIn(server.boot_id, first_data)
                    self.assertIn('"dev": true', first_data)
                finally:
                    server.stop()
                    rt.close()
                    log_mod.reset_logging()


if __name__ == "__main__":
    unittest.main()
