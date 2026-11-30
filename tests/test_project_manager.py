"""ProjectManager(F1) 단위 테스트. 실행: python3 -m unittest -v test_project_manager.py"""

import json
import tempfile
import unittest
from pathlib import Path

from project_manager import ProjectError, ProjectManager


def make_manager():
    """id와 시각을 고정해 결과를 재현할 수 있는 ProjectManager."""
    counter = {"id": 0, "t": 0}

    def next_id():
        counter["id"] += 1
        return f"id{counter['id']:03d}"

    def clock():
        counter["t"] += 1
        return f"2026-11-24T09:00:{counter['t']:02d}+00:00"

    return ProjectManager(id_factory=next_id, clock=clock)


def make_sample(pm):
    """창호 샘플: 슬롯 압출물 1, 슬라이딩 바 1, 하드웨어 1, 결합부 2."""
    p = pm.create_project("창호 A형", "테스트 프로젝트", author="kim")
    frame = pm.add_part(p.id, "프레임", "slot_extrusion", alloy_code="A6063-T5")
    bar = pm.add_part(p.id, "유리 비드", "sliding_bar", alloy_code="A6063-T5")
    runner = pm.add_part(p.id, "런너", "hardware", material="STS304")
    j1 = pm.add_joint(p.id, "비드 결합부", frame.id, bar.id, "sliding_bar", "one_side_press")
    j2 = pm.add_joint(p.id, "런너 결합부", frame.id, runner.id, "hardware", "sliding")
    return p, frame, bar, runner, j1, j2


class TestProject(unittest.TestCase):
    def setUp(self):
        self.pm = make_manager()

    def test_create_project_starts_at_version_1(self):
        p = self.pm.create_project("창호 A형", author="kim")
        self.assertEqual(p.current_version, 1)
        self.assertFalse(p.dirty)
        self.assertEqual(self.pm.list_versions(p.id)[0]["note"], "프로젝트 생성")

    def test_duplicate_project_name_rejected(self):
        self.pm.create_project("창호 A형")
        with self.assertRaises(ProjectError) as e:
            self.pm.create_project("창호 A형")
        self.assertEqual(e.exception.code, "DUPLICATE_PROJECT_NAME")

    def test_empty_name_rejected(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.create_project("   ")
        self.assertEqual(e.exception.code, "EMPTY_NAME")

    def test_list_projects_summary(self):
        p, *_ = make_sample(self.pm)
        summary = self.pm.list_projects()[0]
        self.assertEqual(summary["parts"], 3)
        self.assertEqual(summary["joints"], 2)
        self.assertTrue(summary["uncommitted_changes"])

    def test_rename_and_delete_project(self):
        p = self.pm.create_project("창호 A형")
        self.pm.rename_project(p.id, "창호 B형")
        self.assertEqual(self.pm.get_project(p.id).name, "창호 B형")
        self.pm.delete_project(p.id)
        with self.assertRaises(ProjectError) as e:
            self.pm.get_project(p.id)
        self.assertEqual(e.exception.code, "PROJECT_NOT_FOUND")

    def test_rename_is_applied_without_draft(self):
        # 이름은 버전 내용(부품·결합부)에 없으므로 바로 반영되고 커밋할 거리를 만들지 않는다
        p = self.pm.create_project("창호 A형")
        before = p.updated_at
        self.pm.rename_project(p.id, "창호 B형")
        self.assertFalse(self.pm.get_project(p.id).dirty)
        self.assertNotEqual(self.pm.get_project(p.id).updated_at, before)
        with self.assertRaises(ProjectError) as e:
            self.pm.commit(p.id, author="kim")
        self.assertEqual(e.exception.code, "NOTHING_TO_COMMIT")


class TestParts(unittest.TestCase):
    def setUp(self):
        self.pm = make_manager()
        self.p = self.pm.create_project("창호 A형")

    def test_extrusion_requires_alloy_code(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.add_part(self.p.id, "프레임", "slot_extrusion")
        self.assertEqual(e.exception.code, "ALLOY_REQUIRED")

    def test_hardware_requires_material_and_no_alloy(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.add_part(self.p.id, "런너", "hardware")
        self.assertEqual(e.exception.code, "MATERIAL_REQUIRED")
        with self.assertRaises(ProjectError) as e:
            self.pm.add_part(self.p.id, "런너", "hardware", alloy_code="A6063-T5", material="STS304")
        self.assertEqual(e.exception.code, "ALLOY_NOT_ALLOWED")

    def test_unknown_part_kind(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.add_part(self.p.id, "부품", "plastic", alloy_code="X")
        self.assertEqual(e.exception.code, "INVALID_PART_KIND")

    def test_duplicate_part_name(self):
        self.pm.add_part(self.p.id, "프레임", "slot_extrusion", alloy_code="A6063-T5")
        with self.assertRaises(ProjectError) as e:
            self.pm.add_part(self.p.id, "프레임", "slot_extrusion", alloy_code="A6063-T5")
        self.assertEqual(e.exception.code, "DUPLICATE_PART_NAME")

    def test_copy_part_names(self):
        frame = self.pm.add_part(self.p.id, "프레임", "slot_extrusion", alloy_code="A6063-T5")
        c1 = self.pm.copy_part(self.p.id, frame.id)
        c2 = self.pm.copy_part(self.p.id, frame.id)
        self.assertEqual(c1.name, "프레임 (복사)")
        self.assertEqual(c2.name, "프레임 (복사 2)")
        self.assertNotEqual(c1.id, frame.id)
        self.assertEqual(c1.alloy_code, "A6063-T5")

    def test_update_part_alloy(self):
        frame = self.pm.add_part(self.p.id, "프레임", "slot_extrusion", alloy_code="A6063-T5")
        updated = self.pm.update_part(self.p.id, frame.id, alloy_code="A6063-T6")
        self.assertEqual(updated.alloy_code, "A6063-T6")

    def test_cannot_change_part_id(self):
        frame = self.pm.add_part(self.p.id, "프레임", "slot_extrusion", alloy_code="A6063-T5")
        with self.assertRaises(ProjectError) as e:
            self.pm.update_part(self.p.id, frame.id, id="x")
        self.assertEqual(e.exception.code, "INVALID_FIELD")


class TestJoints(unittest.TestCase):
    def setUp(self):
        self.pm = make_manager()
        self.p, self.frame, self.bar, self.runner, self.j1, self.j2 = make_sample(self.pm)

    def test_valid_joints_registered(self):
        self.assertEqual(len(self.pm.get_project(self.p.id).joints), 2)

    def test_available_methods_per_target(self):
        bar = [m["label"] for m in self.pm.available_methods("sliding_bar")]
        hw = [m["label"] for m in self.pm.available_methods("hardware")]
        self.assertEqual(bar, ["슬라이딩 결합", "편측 압입형 결합", "양측 압입형 결합"])
        self.assertEqual(hw, ["슬라이딩 결합", "경첩 결합"])

    def test_hinge_not_allowed_for_sliding_bar(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.add_joint(self.p.id, "잘못된 결합", self.frame.id, self.bar.id, "sliding_bar", "hinge")
        self.assertEqual(e.exception.code, "INVALID_METHOD_FOR_TARGET")

    def test_press_not_allowed_for_hardware(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.add_joint(self.p.id, "잘못된 결합", self.frame.id, self.runner.id, "hardware", "two_side_press")
        self.assertEqual(e.exception.code, "INVALID_METHOD_FOR_TARGET")

    def test_mate_kind_must_match_target(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.add_joint(self.p.id, "잘못된 결합", self.frame.id, self.runner.id, "sliding_bar", "sliding")
        self.assertEqual(e.exception.code, "MATE_KIND_MISMATCH")

    def test_slot_part_must_be_slot_extrusion(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.add_joint(self.p.id, "잘못된 결합", self.bar.id, self.runner.id, "hardware", "sliding")
        self.assertEqual(e.exception.code, "SLOT_PART_KIND")

    def test_same_part_rejected(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.add_joint(self.p.id, "잘못된 결합", self.frame.id, self.frame.id, "sliding_bar", "sliding")
        self.assertEqual(e.exception.code, "SAME_PART")

    def test_copy_joint(self):
        c = self.pm.copy_joint(self.p.id, self.j1.id)
        self.assertEqual(c.name, "비드 결합부 (복사)")
        self.assertEqual(c.method, "one_side_press")
        self.assertNotEqual(c.id, self.j1.id)

    def test_update_joint_method_validated(self):
        updated = self.pm.update_joint(self.p.id, self.j1.id, method="two_side_press")
        self.assertEqual(updated.method, "two_side_press")
        with self.assertRaises(ProjectError) as e:
            self.pm.update_joint(self.p.id, self.j1.id, method="hinge")
        self.assertEqual(e.exception.code, "INVALID_METHOD_FOR_TARGET")
        # 실패한 변경은 반영되지 않는다
        self.assertEqual(self.pm.get_project(self.p.id).joints[self.j1.id].method, "two_side_press")

    def test_part_in_use_cannot_be_deleted(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.delete_part(self.p.id, self.bar.id)
        self.assertEqual(e.exception.code, "PART_IN_USE")
        self.pm.delete_joint(self.p.id, self.j1.id)
        self.pm.delete_part(self.p.id, self.bar.id)
        self.assertNotIn(self.bar.id, self.pm.get_project(self.p.id).parts)

    def test_changing_part_kind_that_breaks_joint_rejected(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.update_part(self.p.id, self.bar.id, kind="hardware", alloy_code=None, material="STS304")
        self.assertEqual(e.exception.code, "MATE_KIND_MISMATCH")
        self.assertEqual(self.pm.get_project(self.p.id).parts[self.bar.id].kind, "sliding_bar")


class TestVersions(unittest.TestCase):
    def setUp(self):
        self.pm = make_manager()
        self.p, self.frame, self.bar, self.runner, self.j1, self.j2 = make_sample(self.pm)

    def test_commit_creates_version_2(self):
        v = self.pm.commit(self.p.id, author="kim", note="부품 3, 결합부 2 등록")
        self.assertEqual(v.number, 2)
        self.assertFalse(self.pm.get_project(self.p.id).dirty)
        self.assertEqual(self.pm.list_versions(self.p.id)[1]["joints"], 2)

    def test_nothing_to_commit(self):
        self.pm.commit(self.p.id, author="kim")
        with self.assertRaises(ProjectError) as e:
            self.pm.commit(self.p.id, author="kim")
        self.assertEqual(e.exception.code, "NOTHING_TO_COMMIT")

    def test_snapshot_is_immutable(self):
        self.pm.commit(self.p.id, author="kim")
        self.pm.update_part(self.p.id, self.frame.id, alloy_code="A6063-T6")
        snap = self.pm.get_version(self.p.id, 2).snapshot
        self.assertEqual(snap["parts"][self.frame.id]["alloy_code"], "A6063-T5")

    def test_diff_versions(self):
        self.pm.commit(self.p.id, author="kim")                                   # v2
        self.pm.update_joint(self.p.id, self.j1.id, method="two_side_press")
        self.pm.delete_joint(self.p.id, self.j2.id)
        self.pm.add_part(self.p.id, "경첩", "hardware", material="SCS13")
        self.pm.commit(self.p.id, author="lee", note="방식 변경")                  # v3
        diff = self.pm.diff_versions(self.p.id, 2, 3)
        self.assertEqual(diff["parts"]["added"], ["경첩"])
        self.assertEqual(diff["joints"]["removed"], ["런너 결합부"])
        self.assertEqual(diff["joints"]["changed"], [{"name": "비드 결합부", "fields": ["method"]}])

    def test_restore_creates_new_version(self):
        self.pm.commit(self.p.id, author="kim")                                   # v2
        self.pm.delete_joint(self.p.id, self.j2.id)
        self.pm.commit(self.p.id, author="kim", note="런너 결합부 삭제")            # v3
        v = self.pm.restore_version(self.p.id, 2, author="kim")                   # v4
        self.assertEqual(v.number, 4)
        self.assertEqual(v.note, "v2 복원")
        self.assertIn(self.j2.id, self.pm.get_project(self.p.id).joints)
        self.assertEqual(len(self.pm.list_versions(self.p.id)), 4)

    def test_version_not_found(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.get_version(self.p.id, 99)
        self.assertEqual(e.exception.code, "VERSION_NOT_FOUND")


class TestCopyAndPersistence(unittest.TestCase):
    def setUp(self):
        self.pm = make_manager()
        self.p, self.frame, self.bar, self.runner, self.j1, self.j2 = make_sample(self.pm)
        self.pm.commit(self.p.id, author="kim")

    def test_copy_project_remaps_ids(self):
        c = self.pm.copy_project(self.p.id, "창호 A형 개량", author="lee")
        self.assertEqual(len(c.parts), 3)
        self.assertEqual(len(c.joints), 2)
        self.assertTrue(set(c.parts).isdisjoint(self.pm.get_project(self.p.id).parts))
        for joint in c.joints.values():
            self.assertIn(joint.slot_part_id, c.parts)
            self.assertIn(joint.mate_part_id, c.parts)
        self.assertEqual(self.pm.list_versions(c.id)[-1]["note"], "'창호 A형' v2에서 복사")

    def test_copy_is_independent(self):
        c = self.pm.copy_project(self.p.id, "창호 A형 개량")
        bar_copy = next(p for p in c.parts.values() if p.name == "유리 비드")
        self.pm.update_part(c.id, bar_copy.id, alloy_code="A6063-T6")
        self.assertEqual(self.pm.get_project(self.p.id).parts[self.bar.id].alloy_code, "A6063-T5")

    def test_export_import_roundtrip(self):
        text = self.pm.export_json(self.p.id)
        other = make_manager()
        q = other.import_json(text)
        self.assertEqual(q.name, "창호 A형")
        self.assertEqual(len(q.joints), 2)
        self.assertEqual(q.current_version, 2)
        self.assertEqual(other.export_json(q.id), text)

    def test_import_duplicate_rejected(self):
        text = self.pm.export_json(self.p.id)
        with self.assertRaises(ProjectError) as e:
            self.pm.import_json(text)
        self.assertEqual(e.exception.code, "DUPLICATE_PROJECT_ID")

    def test_import_rejects_unsafe_id(self):
        data = json.loads(self.pm.export_json(self.p.id))
        for bad in ("../evil", "a/b", "", "x" * 65):
            data["id"] = bad
            with self.subTest(id=bad), self.assertRaises(ProjectError) as e:
                make_manager().import_json(json.dumps(data))
            self.assertEqual(e.exception.code, "INVALID_ID")


class TestJointDimensions(unittest.TestCase):
    """결합부 치수: 임시 저장 → 커밋하면 버전에 남고, 복사·비교·가져오기에서도 유지된다."""

    def setUp(self):
        self.pm = make_manager()
        self.p, self.frame, self.bar, self.runner, self.j1, self.j2 = make_sample(self.pm)
        self.pm.commit(self.p.id, author="kim")  # v2

    def test_new_joint_has_empty_dimensions(self):
        self.assertEqual(self.j1.dimensions, {})

    def test_dimensions_are_versioned_and_diffed(self):
        dims = {"hook.L": {"nominal": 10.0, "kind": "open"}}
        self.pm.update_joint(self.p.id, self.j1.id, dimensions=dims)
        c = self.pm.pending_changes(self.p.id)
        self.assertEqual(c["joints"]["changed"], [{"name": "비드 결합부", "fields": ["dimensions"]}])
        self.pm.commit(self.p.id, author="kim")  # v3
        self.assertEqual(self.pm.get_version(self.p.id, 3).snapshot["joints"][self.j1.id]["dimensions"], dims)
        self.assertEqual(self.pm.get_version(self.p.id, 2).snapshot["joints"][self.j1.id]["dimensions"], {})
        # 저장된 사전을 밖에서 바꿔도 버전 스냅숏은 그대로
        dims["hook.L"]["nominal"] = 99
        self.assertEqual(self.pm.get_version(self.p.id, 3).snapshot["joints"][self.j1.id]["dimensions"]["hook.L"]["nominal"], 10.0)

    def test_copy_keeps_dimensions(self):
        self.pm.update_joint(self.p.id, self.j1.id, dimensions={"hook.t": {"nominal": 1.0, "kind": "wall"}})
        c = self.pm.copy_joint(self.p.id, self.j1.id)
        self.assertEqual(c.dimensions, {"hook.t": {"nominal": 1.0, "kind": "wall"}})

    def test_non_dict_rejected(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.update_joint(self.p.id, self.j1.id, dimensions=[1, 2])
        self.assertEqual(e.exception.code, "INVALID_DIMENSIONS")

    def test_old_files_without_dimensions_still_import(self):
        data = json.loads(self.pm.export_json(self.p.id))
        for j in data["joints"].values():
            j.pop("dimensions")
        for v in data["versions"]:
            for j in v["snapshot"]["joints"].values():
                j.pop("dimensions")
        q = make_manager().import_json(json.dumps(data))
        self.assertEqual(q.joints[self.j1.id].dimensions, {})


class TestImportValidation(unittest.TestCase):
    """가져올 때 현재 상태와 모든 버전 스냅숏을 검사한다. 틀리면 아무것도 등록하지 않는다."""

    def setUp(self):
        pm = make_manager()
        self.p, self.frame, self.bar, self.runner, self.j1, self.j2 = make_sample(pm)
        pm.commit(self.p.id, author="kim")            # v2: 부품 3, 결합부 2
        pm.delete_joint(self.p.id, self.j2.id)
        pm.commit(self.p.id, author="kim")            # v3: 결합부 1
        self.data = json.loads(pm.export_json(self.p.id))

    def assertRejected(self, data, code, *fragments):
        target = make_manager()
        with self.assertRaises(ProjectError) as e:
            target.import_json(json.dumps(data))
        self.assertEqual(e.exception.code, code)
        for f in fragments:
            self.assertIn(f, e.exception.message)
        self.assertEqual(target.list_projects(), [])  # 일부만 등록되지 않음

    def test_valid_file_still_imports(self):
        q = make_manager().import_json(json.dumps(self.data))
        self.assertEqual(q.current_version, 3)

    def test_rule_violation_inside_old_snapshot(self):
        # v2 스냅숏의 하드웨어 부품에 합금 번호를 넣음 → 복원하면 규칙 위반이 될 내용
        self.data["versions"][1]["snapshot"]["parts"][self.runner.id]["alloy_code"] = "A6063-T5"
        self.assertRejected(self.data, "INVALID_VERSION_DATA", "v2 스냅숏", "ALLOY_NOT_ALLOWED")

    def test_unknown_field_inside_snapshot(self):
        self.data["versions"][1]["snapshot"]["joints"][self.j1.id]["모르는항목"] = 1
        self.assertRejected(self.data, "INVALID_VERSION_DATA", "v2 스냅숏")

    def test_snapshot_joint_points_to_missing_part(self):
        del self.data["versions"][1]["snapshot"]["parts"][self.runner.id]
        self.assertRejected(self.data, "INVALID_VERSION_DATA", "v2 스냅숏", "PART_NOT_FOUND")

    def test_snapshot_without_parts(self):
        self.data["versions"][2]["snapshot"] = {"joints": {}}
        self.assertRejected(self.data, "INVALID_VERSION_DATA", "v3 스냅숏")

    def test_key_and_id_must_match(self):
        snap_parts = self.data["versions"][1]["snapshot"]["parts"]
        snap_parts["other"] = snap_parts.pop(self.runner.id)
        self.assertRejected(self.data, "INVALID_VERSION_DATA", "v2 스냅숏")

    def test_version_numbers_must_be_continuous(self):
        del self.data["versions"][1]
        self.assertRejected(self.data, "INVALID_VERSION_DATA", "빠짐없이")

    def test_empty_history(self):
        self.data["versions"] = []
        self.assertRejected(self.data, "INVALID_VERSION_DATA", "버전 이력이 없습니다")

    def test_current_state_checked_too(self):
        self.data["parts"][self.bar.id]["kind"] = "로봇"
        self.assertRejected(self.data, "INVALID_PROJECT_DATA", "현재 상태", "INVALID_PART_KIND")

    def test_restore_works_for_every_imported_version(self):
        pm = make_manager()
        q = pm.import_json(json.dumps(self.data))
        for n in (1, 2, 3):
            with self.subTest(version=n):
                pm.restore_version(q.id, n, author="kim")


class TestPendingChanges(unittest.TestCase):
    def setUp(self):
        self.pm = make_manager()
        self.p, self.frame, self.bar, self.runner, self.j1, self.j2 = make_sample(self.pm)

    def test_before_first_commit_everything_is_added(self):
        c = self.pm.pending_changes(self.p.id)
        self.assertTrue(c["dirty"])
        self.assertEqual(c["from_version"], 1)
        self.assertEqual(sorted(c["parts"]["added"]), ["런너", "유리 비드", "프레임"])
        self.assertEqual(sorted(c["joints"]["added"]), ["런너 결합부", "비드 결합부"])

    def test_after_commit_nothing_pending(self):
        self.pm.commit(self.p.id, author="kim")
        c = self.pm.pending_changes(self.p.id)
        self.assertFalse(c["dirty"])
        self.assertEqual(c["parts"], {"added": [], "removed": [], "changed": []})

    def test_change_and_remove_are_listed(self):
        self.pm.commit(self.p.id, author="kim")
        self.pm.update_joint(self.p.id, self.j1.id, method="two_side_press")
        self.pm.delete_joint(self.p.id, self.j2.id)
        c = self.pm.pending_changes(self.p.id)
        self.assertEqual(c["from_version"], 2)
        self.assertEqual(c["joints"]["removed"], ["런너 결합부"])
        self.assertEqual(c["joints"]["changed"], [{"name": "비드 결합부", "fields": ["method"]}])


class TestDiscardChanges(unittest.TestCase):
    """임시 저장한 변경 취소: 마지막 버전 내용으로 되돌리고 새 버전은 만들지 않는다."""

    def setUp(self):
        self.pm = make_manager()
        self.p, self.frame, self.bar, self.runner, self.j1, self.j2 = make_sample(self.pm)
        self.pm.commit(self.p.id, author="kim")  # v2
        self.committed = self.pm.export_json(self.p.id)

    def test_discard_reverts_parts_and_joints(self):
        self.pm.delete_joint(self.p.id, self.j2.id)
        self.pm.update_part(self.p.id, self.runner.id, material="AL5052")
        self.pm.add_part(self.p.id, "새 부품", "hardware", material="STS316")
        self.assertTrue(self.pm.get_project(self.p.id).dirty)
        self.pm.discard_changes(self.p.id)
        p = self.pm.get_project(self.p.id)
        self.assertFalse(p.dirty)
        self.assertEqual(p.current_version, 2)  # 새 버전 없음
        self.assertEqual(sorted(x.name for x in p.parts.values()), ["런너", "유리 비드", "프레임"])
        self.assertEqual(p.parts[self.runner.id].material, "STS304")
        self.assertEqual(len(p.joints), 2)
        self.assertEqual(self.pm.pending_changes(self.p.id)["joints"], {"added": [], "removed": [], "changed": []})

    def test_nothing_to_discard(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.discard_changes(self.p.id)
        self.assertEqual(e.exception.code, "NOTHING_TO_DISCARD")

    def test_discarded_state_is_independent_of_history(self):
        # 되돌린 뒤 고쳐도 저장된 버전 스냅숏은 바뀌지 않아야 한다
        self.pm.delete_joint(self.p.id, self.j2.id)
        self.pm.discard_changes(self.p.id)
        self.pm.update_part(self.p.id, self.runner.id, material="AL5052")
        snap = self.pm.get_version(self.p.id, 2).snapshot
        self.assertEqual(snap["parts"][self.runner.id]["material"], "STS304")


class TestDirectoryStorage(unittest.TestCase):
    def setUp(self):
        self.pm = make_manager()
        self.p, *_ = make_sample(self.pm)
        self.pm.commit(self.p.id, author="kim")
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "projects"

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_and_load_roundtrip(self):
        path = self.pm.save_project(self.p.id, self.dir)
        self.assertEqual(path, self.dir / f"{self.p.id}.json")
        self.assertFalse(list(self.dir.glob("*.tmp")))
        other = make_manager()
        result = other.load_directory(self.dir)
        self.assertEqual(result, {"loaded": [self.p.id], "errors": []})
        self.assertEqual(other.export_json(self.p.id), self.pm.export_json(self.p.id))

    def test_save_overwrites(self):
        self.pm.save_project(self.p.id, self.dir)
        self.pm.rename_project(self.p.id, "창호 B형")
        self.pm.save_project(self.p.id, self.dir)
        other = make_manager()
        other.load_directory(self.dir)
        self.assertEqual(other.get_project(self.p.id).name, "창호 B형")

    def test_delete_saved(self):
        self.pm.save_project(self.p.id, self.dir)
        self.pm.delete_saved(self.p.id, self.dir)
        self.assertFalse((self.dir / f"{self.p.id}.json").exists())
        self.pm.delete_saved(self.p.id, self.dir)  # 없어도 오류 없음

    def test_broken_file_is_skipped_and_reported(self):
        self.pm.save_project(self.p.id, self.dir)
        (self.dir / "broken.json").write_text("{ 깨진", encoding="utf-8")
        (self.dir / "partial.json").write_text('{"id": "abc"}', encoding="utf-8")
        result = make_manager().load_directory(self.dir)
        self.assertEqual(result["loaded"], [self.p.id])
        self.assertEqual(sorted(e["file"] for e in result["errors"]), ["broken.json", "partial.json"])

    def test_missing_directory_loads_nothing(self):
        self.assertEqual(make_manager().load_directory(self.dir / "없음"), {"loaded": [], "errors": []})

    def test_unsafe_id_cannot_be_saved(self):
        with self.assertRaises(ProjectError) as e:
            self.pm.delete_saved("../x", self.dir)
        self.assertEqual(e.exception.code, "INVALID_ID")


if __name__ == "__main__":
    unittest.main(verbosity=2)
