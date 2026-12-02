"""AccessControl 단위 테스트와 WebApp 권한 확인 (역할 정의는 data/access_roles.json을 그대로 읽는다)."""

import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

from access_control import AccessControl, AccessError
from standards_library import StandardsLibrary
from web_app import WebApp

USERS = {"users": {"김설계": "designer", "박관리": "standards_admin", "이열람": "viewer"}, "default_role": "viewer"}


class TestAccessControl(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.users = Path(self.tmp.name) / "users.json"
        self.users.write_text(json.dumps(USERS, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_disabled_without_users_file(self):
        ac = AccessControl.load(users_path=Path(self.tmp.name) / "없음.json")
        self.assertFalse(ac.enabled)
        for action in ("read", "calculate", "edit_project", "change_settings"):
            ac.check("", action)                                         # 모두 허용
        self.assertIn("권한 확인을 하지 않습니다", ac.describe("")["note"])

    def test_roles_from_data_file(self):
        ac = AccessControl.load(users_path=self.users)
        self.assertTrue(ac.enabled)
        expect = {"이열람": {"read", "calculate"}, "김설계": {"read", "calculate", "edit_project"},
                  "박관리": {"read", "calculate", "edit_project", "change_settings"}}
        for user, allowed in expect.items():
            for action in ("read", "calculate", "edit_project", "change_settings"):
                with self.subTest(user=user, action=action):
                    if action in allowed:
                        ac.check(user, action)
                    else:
                        with self.assertRaises(AccessError) as cm:
                            ac.check(user, action)
                        self.assertEqual(cm.exception.code, "FORBIDDEN")
                        self.assertIn(user, cm.exception.message)
        self.assertEqual(ac.role_of("모르는 사람"), "viewer")             # default_role
        self.assertEqual(ac.role_of(""), "viewer")
        self.assertEqual(ac.describe("김설계")["role_label"], "설계자")

    def test_bad_files_rejected(self):
        roles = json.loads((Path(__file__).resolve().parent.parent / "data" / "access_roles.json").read_text(encoding="utf-8"))
        with self.assertRaises(AccessError):
            AccessControl(roles, {"users": {"a": "없는역할"}})
        with self.assertRaises(AccessError):
            AccessControl(roles, {"users": {}, "default_role": "없는역할"})
        self.users.write_text("{깨짐", encoding="utf-8")
        with self.assertRaises(AccessError) as cm:
            AccessControl.load(users_path=self.users)
        self.assertEqual(cm.exception.code, "bad_users")


class TestWebAppPermissions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        users = Path(self.tmp.name) / "users.json"
        users.write_text(json.dumps(USERS, ensure_ascii=False), encoding="utf-8")
        self.app = WebApp(StandardsLibrary.load(), projects_dir=Path(self.tmp.name) / "projects", users_path=users)

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, method, target, body=None, user=""):
        raw = b"" if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        h = {"Content-Type": "application/json", "Host": "127.0.0.1:8000"}
        if user:
            h["X-Author"] = quote(user)
        return self.app.handle(method, target, raw, h)

    def test_viewer_reads_and_calculates_but_cannot_edit(self):
        self.assertEqual(self.call("GET", "/api/projects", user="이열람").status, 200)
        res = self.call("POST", "/api/projects", {"name": "열람자 시험", "author": "이열람"}, user="이열람")
        self.assertEqual(res.status, 403)
        self.assertEqual(res.json()["error"]["code"], "FORBIDDEN")
        self.assertIn("열람자", res.json()["error"]["message"])
        self.assertEqual(self.call("POST", "/api/projects", {"name": "이름 없음", "author": "x"}).status, 403)

    def test_designer_edits_but_cannot_change_settings(self):
        res = self.call("POST", "/api/projects", {"name": "설계자 시험", "author": "김설계"}, user="김설계")
        self.assertEqual(res.status, 201)
        self.assertEqual(self.call("PATCH", "/api/settings", {"judgment_mode": "worst_case_only"}, user="김설계").status, 403)
        self.assertEqual(self.call("PATCH", "/api/settings", {"judgment_mode": "worst_case_only"}, user="박관리").status, 200)

    def test_whoami(self):
        me = self.call("GET", "/api/whoami", user="박관리").json()
        self.assertEqual((me["enabled"], me["role"], me["role_label"]), (True, "standards_admin", "기준 관리자"))
        self.assertIn("change_settings", me["actions"])
        anon = WebApp(StandardsLibrary.load()).handle("GET", "/api/whoami").json()
        self.assertFalse(anon["enabled"])                                  # 사람별 역할 파일이 없으면 꺼짐


if __name__ == "__main__":
    unittest.main()
