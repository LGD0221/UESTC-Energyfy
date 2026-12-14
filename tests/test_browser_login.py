import socket
import unittest

from uestc_energy.core import auth, browser_login
from uestc_energy.core.client import Client


class BrowserLoginTests(unittest.TestCase):
    def test_extract_uestc_cookies_and_fingerprint(self):
        raw = [
            {"name": "other", "value": "x", "domain": ".example.com", "path": "/"},
            {"name": auth.PORTAL_COOKIE, "value": "portal-token-123", "domain": ".uestc.edu.cn", "path": "/"},
            {"name": auth.BFP_COOKIE, "value": "A1B2C3D4" * 4, "domain": "idas.uestc.edu.cn", "path": "/"},
            {"name": "CASTGC", "value": "TGT-123", "domain": "idas.uestc.edu.cn", "path": "/authserver"},
        ]
        cookies, fp = browser_login.extract_uestc_cookies(raw)
        self.assertEqual(len(cookies), 3)
        self.assertTrue(browser_login._has_portal_cookie(cookies))
        self.assertEqual(fp, "A1B2C3D4" * 4)

    def test_ws_frame_roundtrip_over_socketpair(self):
        s1, s2 = socket.socketpair()
        try:
            payload = ("hello-cdp-" * 50).encode("utf-8")  # > 126 bytes to exercise 16-bit length
            s1.sendall(browser_login._ws_encode_client_frame(payload, opcode=0x1))
            fin, opcode, decoded = browser_login._ws_read_frame(s2)
            self.assertTrue(fin)
            self.assertEqual(opcode, 0x1)
            self.assertEqual(decoded, payload)
        finally:
            s1.close()
            s2.close()

    def test_client_import_cookies_and_ensure_skips_cas_when_portal_ready(self):
        state = {}
        user = {"username": "20260001", "password": "pwd"}
        c1 = Client(user, state)
        c1.import_cookies([
            {"name": auth.PORTAL_COOKIE, "value": "valid-portal-cookie", "domain": ".uestc.edu.cn", "path": "/"},
        ])
        self.assertIn("20260001", state.get("sessions", {}))

        # 新建 Client 恢复缓存时，因已有门户会话 Cookie，ensure() 直接返回不重新登录 CAS
        c2 = Client(user, state)
        session = c2.ensure()
        self.assertTrue(auth.portal_ready(session))


if __name__ == "__main__":
    unittest.main()
