"""CoatingCorrector 단위 테스트 (수계산 대조). 두께는 식 확인용 예시 값이며 기준값이 아니다."""

import unittest

from calc_trace_recorder import CalcTraceRecorder
from coating_corrector import CoatingCorrector
from surface_finish_setter import FinishRange, Layer


def finish(part, k, outer, inner=None):
    inner = inner or outer
    return FinishRange(part, "powder", "분체 도장", None, "직접 입력", k, Layer(*outer), Layer(*inner), inner != outer)


class TestCoatingCorrector(unittest.TestCase):
    def test_clearance_reduction_two_faces(self):
        a = finish("slot", 1.0, (60, 120), inner=(30, 80))
        b = finish("mate", 1.0, (50, 100))
        tr = CalcTraceRecorder()
        e = CoatingCorrector().effect("C1", "머리 폭 틈새", a, "inner", b, tr)
        # 2·(1×80 + 1×100)/1000 = 0.36, 2·(1×30 + 1×50)/1000 = 0.16
        self.assertAlmostEqual(e.reduce_max, 0.36)
        self.assertAlmostEqual(e.reduce_min, 0.16)
        self.assertAlmostEqual(e.reduce_center, 0.26)
        # RSS 항: 2·k·(max−min)/2/1000 → A 0.05, B 0.05
        self.assertAlmostEqual(e.terms[0], 0.05)
        self.assertAlmostEqual(e.terms[1], 0.05)
        self.assertEqual(tr.find("coat.C1.max").value, e.reduce_max)

    def test_outer_surface_and_k(self):
        a = finish("slot", 0.5, (20, 30), inner=(0, 0))      # 바깥면은 20~30 µm, k = 0.5
        b = finish("mate", 0.0, (100, 200))                   # k = 0이면 두께와 관계없이 0
        e = CoatingCorrector().effect("C2", "목 틈새", a, "outer", b, CalcTraceRecorder())
        self.assertAlmostEqual(e.reduce_max, 2 * 0.5 * 30 / 1000)
        self.assertAlmostEqual(e.reduce_min, 2 * 0.5 * 20 / 1000)

    def test_overlap_one_face(self):
        a = finish("slot", 1.0, (60, 200))
        b = finish("mate", 1.0, (60, 200))
        e = CoatingCorrector().effect("overlap", "겹침량", a, "outer", b, CalcTraceRecorder(), faces=1)
        self.assertAlmostEqual(e.reduce_min, 0.12)
        self.assertAlmostEqual(e.reduce_max, 0.4)


if __name__ == "__main__":
    unittest.main()
