import unittest

from uestc_energy.core import auth


class _FakeResp:
    def __init__(self, status_code: int, text: str = "", headers: dict | None = None):
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}


class _FakeSession:
    def __init__(self, get_resp: _FakeResp, post_resp: _FakeResp):
        self.cookies = []
        self._get_resp = get_resp
        self._post_resp = post_resp

    def get(self, *args, **kwargs):
        return self._get_resp

    def post(self, *args, **kwargs):
        return self._post_resp


class AuthTests(unittest.TestCase):
    def test_extract_message_handles_nested_tags(self):
        html = '<span id="showErrorTip"><span>您提供的用户名或者密码有误</span></span>'
        self.assertEqual(auth._extract_message(html), "您提供的用户名或者密码有误")

    def test_login_401_surfaces_cas_error_message(self):
        login_page = (
            '<input id="pwdEncryptSalt" value="1234567890abcdef">'
            '<input name="execution" value="e1s1">'
        )
        err_page = '<div id="msg" class="errors">您提供的用户名或者密码有误</div>'
        session = _FakeSession(_FakeResp(200, login_page), _FakeResp(401, err_page))

        with self.assertRaisesRegex(auth.AuthError, "用户名或者密码有误"):
            auth.login(session, "20260001", "wrong")


if __name__ == "__main__":
    unittest.main()
