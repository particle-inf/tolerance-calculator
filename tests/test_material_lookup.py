"""MaterialLookup 단위 테스트. 물성 값은 임시값 파일에서 꺼내 비교한다."""

import unittest

from material_lookup import MaterialError, MaterialLookup
from standards_library import MATERIAL_KEYS, StandardsLibrary


class TestMaterialLookup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = StandardsLibrary.load()
        cls.ml = MaterialLookup(cls.lib)
        cls.bands = sorted((cls.lib.get(i) for i in cls.lib.ids("material.")), key=lambda v: v.get("thickness_upto_mm"))
        cls.alloy = cls.bands[0].get("alloy_temper")

    def test_normalize_variants(self):
        for text in ("A6063-T5", "a6063-t5", "6063-T5", "A6063 T5", " a6063t5 ", "6063_t5"):
            with self.subTest(text=text):
                self.assertEqual(self.ml.normalize(text), "A6063-T5")
        self.assertEqual(self.ml.normalize("6005a-t6"), "A6005A-T6")

    def test_bad_code(self):
        for text in ("", "STS304", "A60-T5", "6063"):
            with self.subTest(text=text), self.assertRaises(MaterialError) as c:
                self.ml.normalize(text)
            self.assertEqual(c.exception.code, "bad_alloy_code")

    def test_lookup_lists_bands_from_file(self):
        r = self.ml.lookup(self.alloy.lower())
        self.assertEqual(r["alloy"], self.alloy)
        self.assertEqual([b["id"] for b in r["bands"]], [b.id for b in self.bands])
        self.assertEqual(r["bands"][0]["value"], {k: self.bands[0].get(k) for k in MATERIAL_KEYS})
        self.assertEqual(r["provisional"], any(b.provisional for b in self.bands))
        self.assertNotIn("selected", r)

    def test_lookup_with_thickness_selects_band(self):
        thick = self.bands[1]
        r = self.ml.lookup(self.alloy, thick.get("thickness_upto_mm"))
        self.assertEqual(r["selected"]["band"], thick.id)
        self.assertEqual(r["selected"]["value"]["sigma_y_MPa"], thick.get("sigma_y_MPa"))

    def test_unknown_alloy_lists_known(self):
        with self.assertRaises(MaterialError) as c:
            self.ml.lookup("A7075-T6")
        self.assertEqual(c.exception.code, "unknown_material")
        self.assertIn(self.alloy, c.exception.message)

    def test_out_of_range_thickness(self):
        with self.assertRaises(MaterialError) as c:
            self.ml.lookup(self.alloy, self.bands[-1].get("thickness_upto_mm") + 1)
        self.assertEqual(c.exception.code, "out_of_range")


if __name__ == "__main__":
    unittest.main()
