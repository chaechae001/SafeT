import unittest

from ai.facility_hazards import FACILITY_HAZARDS
from ai.law_direct_duties import applicable_candidates


class ReviewedWorkplaceParagraphTests(unittest.TestCase):
    def test_exceptions_and_task_specific_evidence(self):
        cases = (
            ("MISPLACED-WORKPLACE-WASTE", "폐비닐을 지정 통 대신 작업장 뒤에 버렸다", "폐기물을 지정 장소에만 버린다"),
            ("MISSING-ROUTE-MARKING", "통로 교차점에 경로 표식이 없다", "통로 교차점에 지워진 표식을 복구했다"),
            ("LOW-PASSAGE-OBSTRUCTION", "통로 바닥 위 190cm 높이에 배관이 튀어나왔다", "복도 바닥 위 210cm 높이에 배관이 튀어나왔다"),
            ("STORED-ITEMS-ON-STAIRS", "계단 디딤판에 물건을 쌓아 놓았다", "계단 옆 보관장에 박스를 쌓아 놓았다"),
            ("UNFENCED-HOT-VESSEL", "뜨거운 케틀로 굴러 떨어질 수 있는데 울타리 높이가 85cm다", "뜨거운 케틀로 굴러 떨어질 수 있는데 울타리 높이가 90cm다"),
            ("DARK-ELEVATED-WORK", "높이 2m인 작업대에서 일하는데 조명이 없다", "높이 1.9m인 작업대에서 일하는데 조명이 없다"),
            ("LOCAL-EXHAUST-RECIRCULATION", "고정식 국소배기의 분진이 다시 작업실로 들어온다", "공기정화장치가 달린 이동식 국소배기에서 분진이 다시 작업실로 들어온다"),
            ("BYPASSED-MACHINE-GUARD", "생산 작업 중 절단기 방호장치를 해체하고 계속 가동했다", "절단기 방호장치를 수리하기 위해 해체한 뒤 원상복구했다"),
            ("GLOVE-ROTATING-PART", "회전축을 다루는 직원의 헐렁한 장갑이 축에 감긴다", "회전축용 장갑을 밀착형으로 교체했다"),
            ("UNPROTECTED-AISLE-CABLE", "통로 바닥 연장선이 카트에 눌리지만 보호대가 없다", "통로 바닥의 연장선에 보호대를 설치해 카트에 눌리지 않는다"),
        )
        for card, observed, other in cases:
            with self.subTest(card=card):
                rule = FACILITY_HAZARDS[card]
                candidate = {"rule": card, "id": "law:02@20260302:" + rule.paragraph}
                self.assertEqual(applicable_candidates([candidate], observed), [candidate])
                self.assertEqual(applicable_candidates([candidate], other), [])

    def test_ambiguous_heights_do_not_supply_the_numeric_condition(self):
        high_work = FACILITY_HAZARDS["DARK-ELEVATED-WORK"]
        self.assertFalse(high_work.matches("높이 2미터 미만인 작업대에서 점검하는데 조명이 없다"))
        fence = FACILITY_HAZARDS["UNFENCED-HOT-VESSEL"]
        self.assertFalse(fence.supports_law("뜨거운 피트로 굴러 떨어질 수 있는데 울타리 높이가 80cm 이상이다"))

    def test_unconfirmed_conditions_can_show_a_card_without_citing_the_paragraph(self):
        for card, text in (
            ("UNFENCED-HOT-VESSEL", "호퍼로 사람이 굴러 떨어질 수 있는데 울타리 높이가 65cm다"),
            ("LOCAL-EXHAUST-RECIRCULATION", "국소배기에서 뽑은 흄이 다시 주방에 들어온다"),
        ):
            with self.subTest(card=card):
                rule = FACILITY_HAZARDS[card]
                self.assertTrue(rule.matches(text))
                self.assertFalse(rule.supports_law(text))
