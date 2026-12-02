"""StandardsLibrary 단위 테스트.

모든 테스트는 저장소의 임시값 파일 data/provisional_values.json을 읽는다.
기대값은 숫자로 적지 않고 같은 파일에서 꺼내 쓴다. 그래서 임시값을 확정값으로 바꿔도
테스트를 고칠 필요가 없다. 오류 처리 테스트는 이 파일을 복사해 한 곳만 망가뜨려 쓴다.
"""

import copy
import json
import math
import tempfile
import unittest
from pathlib import Path

from standards_library import DEFAULT_PATH, MATERIAL_KEYS, StandardsError, StandardsLibrary

STEP = 0.001  # 구간 경계 바로 바깥을 볼 때 쓰는 간격 (mm, 표시 정밀도)


def load_raw():
    return json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))


class FileTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = StandardsLibrary.load()  # 기본 경로 = data/provisional_values.json
        cls.raw = load_raw()

    def by_category(self, category):
        return [self.lib.get(i) for i in self.lib.ids() if self.lib.get(i).category == category]

    def load_modified(self, change):
        """임시값 파일을 복사해 change(data)로 고친 뒤 임시 파일로 저장하고 읽는다."""
        data = copy.deepcopy(self.raw)
        change(data)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "provisional_values.json"
            p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            return StandardsLibrary.load(p)


class TestLoadAndValidate(FileTestCase):
    def test_default_path_is_repository_file(self):
        self.assertEqual(Path(self.lib.origin), DEFAULT_PATH)
        self.assertTrue(DEFAULT_PATH.is_file())

    def test_loads_every_value(self):
        self.assertGreater(len(self.raw["values"]), 0)
        self.assertEqual(sorted(self.lib.ids()), sorted(v["id"] for v in self.raw["values"]))

    def test_values_equal_file_contents(self):
        for raw in self.raw["values"]:
            with self.subTest(id=raw["id"]):
                v = self.lib.get(raw["id"])
                self.assertEqual(v.value, raw["value"])
                self.assertEqual(v.provisional, raw["provisional"])
                self.assertEqual(v.basis, raw["basis"])

    def test_missing_file(self):
        with self.assertRaises(StandardsError) as c:
            StandardsLibrary.load(DEFAULT_PATH.with_name("없는_파일.json"))
        self.assertEqual(c.exception.code, "file_not_found")

    def test_bad_json(self):
        text = DEFAULT_PATH.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "broken.json"
            p.write_text(text[: len(text) // 2], encoding="utf-8")  # 파일 뒤 절반이 잘림
            with self.assertRaises(StandardsError) as c:
                StandardsLibrary.load(p)
        self.assertEqual(c.exception.code, "bad_json")

    def test_no_values_list(self):
        with self.assertRaises(StandardsError) as c:
            self.load_modified(lambda d: d.pop("values"))
        self.assertEqual(c.exception.code, "bad_schema")

    def test_missing_field(self):
        with self.assertRaises(StandardsError) as c:
            self.load_modified(lambda d: d["values"][0].pop("basis"))
        self.assertEqual(c.exception.code, "missing_field")

    def test_duplicate_id(self):
        with self.assertRaises(StandardsError) as c:
            self.load_modified(lambda d: d["values"].append(copy.deepcopy(d["values"][0])))
        self.assertEqual(c.exception.code, "duplicate_id")

    def test_provisional_must_be_bool(self):
        def change(d):
            d["values"][0]["provisional"] = "yes"
        with self.assertRaises(StandardsError) as c:
            self.load_modified(change)
        self.assertEqual(c.exception.code, "bad_value")

    def test_input_dict_is_not_shared(self):
        data = load_raw()
        lib = StandardsLibrary(data)
        first = data["values"][0]
        original = copy.deepcopy(first["value"])
        first["value"]["변경"] = 1
        self.assertEqual(lib.get(first["id"]).value, original)


class TestBasicLookup(FileTestCase):
    def test_expected_ids_exist(self):
        for i in ("coating.powder_max", "coating.anodize_k", "glass.t8_tol", "glass.t15_tol",
                  "gasket.section_tol", "gasket.compression_range", "settings.nominal_undercut_method",
                  "clearance.min.sliding_bar", "clearance.min.hardware", "material.A6063-T5.t_le_12",
                  "material.A6063-T5.t_12_25", "undercut.eps_p_allow", "undercut.K_sb", "undercut.W_req",
                  "undercut.hand_assembly_limit", "undercut.y_min_std", "undercut.friction_angles",
                  "extrusion_tol.wall_le_2", "extrusion_tol.dim_le_10", "extrusion_tol.dim_10_25",
                  "extrusion_tol.dim_25_50"):
            with self.subTest(id=i):
                self.lib.get(i)

    def test_get_key_returns_file_value(self):
        raw = next(v for v in self.raw["values"] if v["id"] == "undercut.K_sb")
        self.assertEqual(self.lib.get("undercut.K_sb").get("judgment"), raw["value"]["judgment"])

    def test_unknown_id(self):
        with self.assertRaises(StandardsError) as c:
            self.lib.get("없는.id")
        self.assertEqual(c.exception.code, "unknown_id")

    def test_unknown_key(self):
        with self.assertRaises(StandardsError) as c:
            self.lib.get("undercut.K_sb").get("없는키")
        self.assertEqual(c.exception.code, "no_key")

    def test_ids_by_prefix(self):
        expected = sorted(v["id"] for v in self.raw["values"] if v["id"].startswith("undercut."))
        self.assertEqual(sorted(self.lib.ids("undercut.")), expected)

    def test_provisional_ids_match_file(self):
        expected = sorted(v["id"] for v in self.raw["values"] if v["provisional"])
        self.assertEqual(sorted(self.lib.provisional_ids()), expected)

    def test_every_value_has_source(self):
        for i in self.lib.ids():
            v = self.lib.get(i)
            with self.subTest(id=i):
                self.assertTrue(v.source)
                if v.provisional:
                    self.assertTrue(v.source.startswith("임시값"))
                    self.assertIn(v.confirm_by, v.source)
                else:
                    self.assertEqual(v.source, v.basis)

    def test_confirmed_value_source_is_basis(self):
        target = self.raw["values"][0]["id"]

        def confirm(d):
            d["values"][0]["provisional"] = False
            d["values"][0]["basis"] = "확정 근거 (시험 보고서 v1)"
        lib = self.load_modified(confirm)
        self.assertEqual(lib.get(target).source, "확정 근거 (시험 보고서 v1)")
        self.assertNotIn(target, lib.provisional_ids())


class TestMaterial(FileTestCase):
    def setUp(self):
        self.bands = sorted(self.by_category("재질"), key=lambda v: v.get("thickness_upto_mm"))
        self.alloy = self.bands[0].get("alloy_temper")

    def test_file_has_two_or_more_bands(self):
        self.assertGreaterEqual(len(self.bands), 2)

    def test_each_band_mid_and_upper_boundary(self):
        for b in self.bands:
            lo, hi = b.get("thickness_over_mm"), b.get("thickness_upto_mm")
            for t in ((lo + hi) / 2, hi):
                with self.subTest(band=b.id, t=t):
                    r = self.lib.material(self.alloy, t)
                    self.assertEqual(r.used[0].id, b.id)
                    self.assertEqual(r.value, {k: b.get(k) for k in MATERIAL_KEYS})

    def test_just_above_boundary_goes_to_next_band(self):
        hi = self.bands[0].get("thickness_upto_mm")
        self.assertEqual(self.lib.material(self.alloy, hi + STEP).used[0].id, self.bands[1].id)

    def test_beyond_last_band(self):
        with self.assertRaises(StandardsError) as c:
            self.lib.material(self.alloy, self.bands[-1].get("thickness_upto_mm") + STEP)
        self.assertEqual(c.exception.code, "out_of_range")

    def test_unknown_alloy(self):
        with self.assertRaises(StandardsError) as c:
            self.lib.material("A9999-T9", 1.0)
        self.assertEqual(c.exception.code, "unknown_material")

    def test_bad_thickness(self):
        with self.assertRaises(StandardsError) as c:
            self.lib.material(self.alloy, 0)
        self.assertEqual(c.exception.code, "bad_thickness")

    def test_mixed_section_takes_lowest_each(self):
        thin, thick = self.bands[0], self.bands[1]
        ts = [thin.get("thickness_upto_mm") / 2, (thick.get("thickness_over_mm") + thick.get("thickness_upto_mm")) / 2]
        r = self.lib.material_for_section(self.alloy, ts)
        self.assertEqual(r.value, {k: min(thin.get(k), thick.get(k)) for k in MATERIAL_KEYS})
        self.assertEqual([v.id for v in r.used], [thin.id, thick.id])
        self.assertEqual(r.provisional, thin.provisional or thick.provisional)
        self.assertEqual(len(r.sources), 2)

    def test_single_band_section(self):
        hi = self.bands[0].get("thickness_upto_mm")
        r = self.lib.material_for_section(self.alloy, [hi / 4, hi / 2, hi])
        self.assertEqual([v.id for v in r.used], [self.bands[0].id])

    def test_empty_section(self):
        with self.assertRaises(StandardsError) as c:
            self.lib.material_for_section(self.alloy, [])
        self.assertEqual(c.exception.code, "no_thickness")


class TestExtrusionTolerance(FileTestCase):
    """압출 공차 조회. 파일에 있는 공차 등급(보통·정밀)마다 같은 규칙을 확인한다."""

    def setUp(self):
        bands = self.by_category("압출 공차")
        self.grades = sorted({b.get("grade") for b in bands})
        self.wall, self.dims = {}, {}
        for g in self.grades:
            mine = [b for b in bands if b.get("grade") == g]
            self.wall[g] = [b for b in mine if b.get("applies_to") == "wall"]
            self.dims[g] = sorted((b for b in mine if b.get("applies_to") == "any"), key=lambda b: b.get("upper_mm"))

    def test_file_has_standard_and_precision_grades(self):
        self.assertEqual(self.grades, ["precision", "standard"])
        self.assertEqual([g["code"] for g in self.lib.extrusion_grades()], ["standard", "precision"])

    def test_each_grade_has_wall_and_dimension_bands(self):
        for g in self.grades:
            with self.subTest(grade=g):
                self.assertTrue(self.wall[g])
                self.assertTrue(self.dims[g])

    def test_dimension_bands_are_contiguous(self):
        for g in self.grades:
            dims = self.dims[g]
            self.assertEqual(dims[0].get("lower_mm"), 0.0)
            for a, b in zip(dims, dims[1:]):
                self.assertEqual(a.get("upper_mm"), b.get("lower_mm"), f"{a.id}와 {b.id} 사이에 빈틈")

    def test_precision_is_not_looser_than_standard(self):
        """같은 치수에서 정밀 공차는 보통 공차보다 크지 않다 (등급 값을 바꿀 때 실수를 잡는다)."""
        for b in self.dims["standard"] + self.wall["standard"]:
            kind = "wall" if b.get("applies_to") == "wall" else "open"
            d = b.get("upper_mm")
            with self.subTest(d=d, kind=kind):
                self.assertLessEqual(self.lib.extrusion_tolerance(d, kind, "precision").value["tol_mm"],
                                     self.lib.extrusion_tolerance(d, kind, "standard").value["tol_mm"])

    def test_default_grade_is_standard(self):
        self.assertEqual(self.lib.extrusion_tolerance(5, "open").used,
                         self.lib.extrusion_tolerance(5, "open", "standard").used)

    def test_each_dimension_band_mid_and_upper_boundary(self):
        for g in self.grades:
            for b in self.dims[g]:
                for d in ((b.get("lower_mm") + b.get("upper_mm")) / 2, b.get("upper_mm")):
                    for kind in ("open", "closed"):
                        with self.subTest(band=b.id, d=d, kind=kind):
                            r = self.lib.extrusion_tolerance(d, kind, g)
                            self.assertEqual(r.used[0].id, b.id)
                            self.assertEqual(r.value["tol_mm"], b.get("tol_mm"))
                            self.assertEqual(r.value["grade"], g)

    def test_just_above_each_boundary_goes_to_next_band(self):
        for g in self.grades:
            for a, b in zip(self.dims[g], self.dims[g][1:]):
                with self.subTest(grade=g, boundary=a.get("upper_mm")):
                    self.assertEqual(self.lib.extrusion_tolerance(a.get("upper_mm") + STEP, "open", g).used[0].id, b.id)

    def test_wall_band_for_thin_wall(self):
        for g in self.grades:
            w = self.wall[g][0]
            for d in (w.get("upper_mm") / 2, w.get("upper_mm")):
                with self.subTest(grade=g, d=d):
                    r = self.lib.extrusion_tolerance(d, "wall", g)
                    self.assertEqual(r.used[0].id, w.id)
                    self.assertEqual(r.value["tol_mm"], w.get("tol_mm"))

    def test_thick_wall_falls_back_to_dimension_band(self):
        for g in self.grades:
            d = self.wall[g][0].get("upper_mm") + STEP
            expected = next(b for b in self.dims[g] if b.get("lower_mm") < d <= b.get("upper_mm"))
            with self.subTest(grade=g):
                self.assertEqual(self.lib.extrusion_tolerance(d, "wall", g).used[0].id, expected.id)

    def test_wall_band_not_used_for_open_dimension(self):
        for g in self.grades:
            d = self.wall[g][0].get("upper_mm") / 2
            with self.subTest(grade=g):
                self.assertIn(self.lib.extrusion_tolerance(d, "open", g).used[0].id, [b.id for b in self.dims[g]])

    def test_beyond_last_band(self):
        for g in self.grades:
            with self.subTest(grade=g), self.assertRaises(StandardsError) as c:
                self.lib.extrusion_tolerance(self.dims[g][-1].get("upper_mm") + STEP, "open", g)
            self.assertEqual(c.exception.code, "out_of_range")

    def test_bad_kind(self):
        with self.assertRaises(StandardsError) as c:
            self.lib.extrusion_tolerance(5, "벽")
        self.assertEqual(c.exception.code, "bad_kind")

    def test_bad_dimension(self):
        with self.assertRaises(StandardsError) as c:
            self.lib.extrusion_tolerance(-1, "open")
        self.assertEqual(c.exception.code, "bad_dimension")

    def test_bad_grade(self):
        with self.assertRaises(StandardsError) as c:
            self.lib.extrusion_tolerance(5, "open", "특급")
        self.assertEqual(c.exception.code, "bad_grade")

    def test_band_without_grade_is_rejected(self):
        """압출 공차 구간에 grade가 없으면 파일을 읽을 때 거절한다 (등급 없는 구간이 조회에서 조용히 빠지지 않게)."""
        data = copy.deepcopy(self.raw)
        band = next(v for v in data["values"] if v["category"] == "압출 공차")
        del band["value"]["grade"]
        with self.assertRaises(StandardsError) as c:
            StandardsLibrary(data)
        self.assertEqual(c.exception.code, "bad_value")


class TestGeneralTolerance(FileTestCase):
    """하드웨어 일반공차 (KS B ISO 2768-1). 기대값은 파일의 등급별 구간에서 꺼낸다."""

    def test_every_class_and_band(self):
        for i in self.lib.ids("general_tol."):
            sv = self.lib.get(i)
            cls = sv.get("class")
            for b in sv.get("bands"):
                for d in ((b["lower_mm"] + b["upper_mm"]) / 2, b["upper_mm"]):
                    with self.subTest(cls=cls, d=d):
                        r = self.lib.general_tolerance(d, cls)
                        self.assertEqual(r.value["tol_mm"], b["tol_mm"])
                        self.assertEqual(r.used[0].id, i)

    def test_four_classes_and_finer_is_tighter(self):
        self.assertEqual(sorted(self.lib.get(i).get("class") for i in self.lib.ids("general_tol.")),
                         ["c", "f", "m", "v"])
        for d in (5, 20, 100):
            with self.subTest(d=d):
                tols = [self.lib.general_tolerance(d, c).value["tol_mm"] for c in ("f", "m", "c")]
                self.assertEqual(tols, sorted(tols))

    def test_errors(self):
        for args, code in (((0.3, "m"), "out_of_range"), ((5000, "m"), "out_of_range"), ((5, "x"), "bad_class"),
                           ((-1, "m"), "bad_dimension")):
            with self.subTest(args=args), self.assertRaises(StandardsError) as c:
                self.lib.general_tolerance(*args)
            self.assertEqual(c.exception.code, code)

    def test_entry_without_bands_is_rejected(self):
        data = copy.deepcopy(self.raw)
        next(v for v in data["values"] if v["category"] == "일반공차")["value"].pop("bands")
        with self.assertRaises(StandardsError) as c:
            StandardsLibrary(data)
        self.assertEqual(c.exception.code, "bad_value")


class TestFormError(FileTestCase):
    def test_band_lookup_and_boundaries(self):
        for i in self.lib.ids("form_error."):
            sv = self.lib.get(i)
            with self.subTest(band=i):
                r = self.lib.form_error(sv.get("upper_mm"))
                self.assertEqual(r.used[0].id, i)
                self.assertEqual((r.value["straight_mm"], r.value["twist_mm"]),
                                 (sv.get("straight_mm"), sv.get("twist_mm")))

    def test_errors(self):
        last = max(self.lib.get(i).get("upper_mm") for i in self.lib.ids("form_error."))
        for length, code in ((0, "bad_length"), (last + STEP, "out_of_range")):
            with self.subTest(length=length), self.assertRaises(StandardsError) as c:
                self.lib.form_error(length)
            self.assertEqual(c.exception.code, code)


class TestGlass(FileTestCase):
    def setUp(self):
        self.glass = [self.lib.get(i) for i in self.lib.ids("glass.")]

    def test_file_has_8_and_15_mm(self):
        self.assertEqual(sorted(g.get("thickness_mm") for g in self.glass), [8, 15])

    def test_each_registered_thickness(self):
        for g in self.glass:
            with self.subTest(id=g.id):
                r = self.lib.glass_tolerance(g.get("thickness_mm"))
                self.assertEqual(r.used[0].id, g.id)
                self.assertEqual(r.value["tol_mm"], g.get("tol_mm"))

    def test_unregistered_thickness(self):
        with self.assertRaises(StandardsError) as c:
            self.lib.glass_tolerance(max(g.get("thickness_mm") for g in self.glass) + 1)
        self.assertEqual(c.exception.code, "unknown_glass")


class TestExpectedResults(FileTestCase):
    def test_cases_exist(self):
        exp = self.lib.expected_results()
        self.assertEqual(len(exp["cases"]), len(self.raw["expected_results"]["cases"]))
        self.assertGreater(len(exp["cases"]), 0)

    def test_missing_expected_results(self):
        lib = self.load_modified(lambda d: d.pop("expected_results"))
        with self.assertRaises(StandardsError) as c:
            lib.expected_results()
        self.assertEqual(c.exception.code, "no_expected_results")

    def test_expected_results_match_current_values(self):
        """임시값을 바꾸고 expected_results를 다시 계산하지 않으면 실패한다 (임시값 확정 절차)."""
        exp = self.lib.expected_results()
        a = exp["assumptions"]
        m = self.lib.get(a["material"])
        E, sy, su = m.get("E_MPa"), m.get("sigma_y_MPa"), m.get("sigma_u_MPa")
        eps = self.lib.get("undercut.eps_p_allow").get("ratio")
        k_sb = self.lib.get("undercut.K_sb").get("judgment")
        self.assertEqual(k_sb, a["K_sb"])
        f = self.lib.get("undercut.friction_angles")
        mu, ta = f.get("mu"), math.tan(math.radians(f.get("alpha_deg")))
        b = a["b_mm"]
        for c in exp["cases"]:
            L, t = c["L_mm"], c["t_mm"]
            with self.subTest(L=L, t=t):
                y_e = sy * L ** 2 / (1.5 * E * t)
                y_max = eps * L ** 2 / (1.5 * t)
                p = min(b * t ** 3 * E * y_max / (4 * L ** 3), su * b * t ** 2 / (4 * L))
                w_ins = p * (mu + ta) / (1 - mu * ta)
                self.assertAlmostEqual(y_e, c["y_e_mm"], delta=0.0005)
                self.assertAlmostEqual(k_sb * y_e, c["y_eff_max_mm"], delta=0.0005)
                self.assertAlmostEqual(y_max, c["y_max_mm"], delta=0.005)
                self.assertAlmostEqual(w_ins, c["W_ins_N_per_mm"], delta=0.005)


if __name__ == "__main__":
    unittest.main()
