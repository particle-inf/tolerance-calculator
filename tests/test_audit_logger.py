"""AuditLogger 단위 테스트 (기록·같은 계산 한 번만·목록·조회·파일 저장)."""

import tempfile
import unittest
from pathlib import Path

from audit_logger import AuditError, AuditLogger, input_hash


def entry(jid="j1", value=1.0, files=None, grade="pass"):
    return {"joint": {"id": jid, "name": "결합부", "rule": "sliding_bar/sliding"},
            "inputs": {"dimensions": {"slot.H1": {"nominal": value}}, "settings": {"judgment_mode": "worst_case_rss"}},
            "standards": {"updated": "2026-12-02", "files": files or [{"file": "a.json", "sha256_12": "abc"}]},
            "user": "김", "trigger": "calc", "project": {"current_version": 1, "dirty": True},
            "result": {"grade": grade, "grade_label": "합격", "causes": [], "key": {"C_min_eff": 0.2}}}


class TestAuditLogger(unittest.TestCase):
    def test_same_calculation_recorded_once(self):
        a = AuditLogger()
        r1 = a.record("p1", entry())
        r2 = a.record("p1", entry())
        self.assertTrue(r1["new"])
        self.assertEqual(r2, {"id": r1["id"], "new": False})
        self.assertEqual(len(a.list("p1")), 1)

    def test_new_record_when_input_or_standards_change(self):
        a = AuditLogger()
        a.record("p1", entry())
        self.assertTrue(a.record("p1", entry(value=2.0))["new"])                                   # 입력이 바뀜
        self.assertTrue(a.record("p1", entry(value=2.0, files=[{"file": "a.json", "sha256_12": "zzz"}]))["new"])  # 기준
        self.assertTrue(a.record("p1", entry(jid="j2"))["new"])                                    # 다른 결합부
        self.assertEqual(len(a.list("p1")), 4)
        self.assertEqual(len(a.list("p1", "j2")), 1)
        self.assertNotEqual(input_hash({"a": 1}, []), input_hash({"a": 2}, []))

    def test_list_newest_first_and_get(self):
        a = AuditLogger()
        ids = [a.record("p1", entry(value=v))["id"] for v in (1.0, 2.0, 3.0)]
        listed = a.list("p1")
        self.assertEqual([r["id"] for r in listed], ids[::-1])
        self.assertEqual(listed[0]["user"], "김")
        self.assertNotIn("inputs", listed[0])                               # 목록은 요약만
        self.assertEqual(a.get("p1", ids[0])["inputs"]["dimensions"]["slot.H1"]["nominal"], 1.0)
        with self.assertRaises(AuditError) as cm:
            a.get("p1", "없음")
        self.assertEqual(cm.exception.code, "RECORD_NOT_FOUND")

    def test_file_storage_appends_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as d:
            a = AuditLogger(Path(d))
            rid = a.record("p1", entry())["id"]
            a.record("p1", entry(value=2.0))
            path = Path(d) / "p1.jsonl"
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 2)
            b = AuditLogger(Path(d))                                      # 서버를 다시 시작해도
            self.assertEqual(b.get("p1", rid)["id"], rid)
            self.assertFalse(b.record("p1", entry(value=2.0))["new"])    # 마지막 기록과 같으면 새로 만들지 않음
            with path.open("a", encoding="utf-8") as f:
                f.write("{broken line\n")                                 # 깨진 줄은 건너뛴다
            self.assertEqual(len(b.list("p1")), 2)
            with self.assertRaises(AuditError):
                b.record("../x", entry())


if __name__ == "__main__":
    unittest.main()
