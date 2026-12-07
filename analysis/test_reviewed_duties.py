import json
import unittest
from pathlib import Path

from ai.law_direct_duties import applicable_candidates, apply_reviewed_duties, reviewed_paragraphs
from ai.risk_law_search.cards import load_cards
from ai.risk_law_search.laws import load_laws
from analysis.audit_law_mapping import REVIEW

ROOT = Path(__file__).resolve().parents[1]


class ReviewedDutyTests(unittest.TestCase):
    def test_equipment_definition_cannot_be_attached_as_duty(self):
        entries = [{"id":"law:02@20260302:art132:p2"}, {"id":"law:02@20260302:art135:p0"}]
        self.assertEqual(applicable_candidates(entries, "승강기 과적"), entries[1:])

    def test_published_rows_match_reviewed_source(self):
        units = load_laws(ROOT / "docs/chroma")[1]
        cards = load_cards(ROOT / "docs/chroma/risk_card_data.md")[0]
        bundle = json.loads((ROOT / "contracts/cards_law_mapping_v2.json").read_text(encoding="utf8"))
        snapshot = json.dumps(bundle, sort_keys=True)
        apply_reviewed_duties(bundle, cards, units)
        self.assertEqual(json.dumps(bundle, sort_keys=True), snapshot)
        for card_id, paragraph in REVIEW.items():
            first = bundle["cards"][card_id]["candidates"][0]
            self.assertEqual(first["id"], "law:02@20260302:" + paragraph)
            self.assertEqual(first["source"], "reviewed_duty")
            self.assertIsNone(first["score"])
            self.assertTrue(first["summary"])
        for row in bundle["cards"].values():
            self.assertLessEqual(len(row["candidates"]), 3)
            self.assertEqual(len({c["id"] for c in row["candidates"]}), len(row["candidates"]))

    def test_hood_circumstances_remain_separate(self):
        fall = {"rule": "elevated_cleaning", "id": "law:02@20260302:art42:p1"}
        hood = {"id": "law:02@20260302:art72:p0"}
        self.assertEqual(applicable_candidates([fall, hood], "조리대에 올라가 후드를 청소"), [fall])
        self.assertEqual(applicable_candidates([fall, hood], "연기가 잘 빠지지 않음"), [hood])
        self.assertEqual(applicable_candidates([fall, hood], "발판에서 떨어질 위험과 연기"), [fall, hood])

    def test_new_duties_require_input_evidence(self):
        for rule, yes, no in (
            ("fryer_oil_fire", "튀김유에 불이 붙었어요", ["튀김 기름이 튀어요", "튀김유에 불이 붙은 적이 없어요"]),
            ("dough_mixer_in_motion", "반죽기가 가동 중일 때 손을 넣어요", ["절단기를 청소해요", "반죽기에 손을 넣지 않아요"]),
            ("noodle_roller_entanglement", "제면기 롤에 손가락이 말려요", ["제면기를 보관해요", "종이 롤에 손이 말려요"]),
        ):
            candidate = {"rule": rule}
            self.assertEqual(applicable_candidates([candidate], yes), [candidate])
            for text in no:
                self.assertEqual(applicable_candidates([candidate], text), [])

    def test_duties_with_conditional_workplace_evidence(self):
        cases = [
            ("dumbwaiter_passenger", "음식 운반용 덤웨이터에 직원이 탑승해 옮겨요",
             ["덤웨이터 문을 열고 몸을 넣어요", "소형화물용 엘리베이터를 수리하려고 탑승했습니다"]),
            ("dumbwaiter_overload", "음식 운반용 승강기에 적재하중을 넘겨 실어요",
             ["음식 운반용 승강기는 적재하중을 넘지 않게 실어요"]),
            ("bulk_hot_splash", "다량의 고열물을 취급할 때 뜨거운 국물이 튀어요",
             ["국을 퍼다가 뜨거운 국물이 튀었어요"]),
            ("wet_workplace_floor", "계단 바닥의 물기에 미끄러져 넘어졌어요",
             ["계단에는 물기가 없고 바닥도 미끄럽지 않아요"]),
        ]
        for rule, include, exclude in cases:
            candidate = {"rule": rule}
            with self.subTest(rule=rule):
                self.assertEqual(applicable_candidates([candidate], include), [candidate])
                for text in exclude:
                    self.assertEqual(applicable_candidates([candidate], text), [])

    def test_freight_lift_overload_needs_equipment_and_overload(self):
        law = {"id": "law:02@20260302:art135:p0", "rule": "dumbwaiter_overload"}
        for text in ("적재 한도를 넘겨 화물용 리프트를 운행한다", "산업용 리프트에 적재하중을 초과해 실었다"):
            self.assertEqual(applicable_candidates([law], text), [law])
        for text in ("화물용 리프트의 정격하중을 확인했다", "적재 한도를 넘겨 손수레를 운행한다",
                     "화물용 리프트는 적재하중을 넘기지 않는다", "적재 한도를 넘겨 화물용 리프트를 운행하지 않는다"):
            self.assertEqual(applicable_candidates([law], text), [])

    def test_administrative_context_does_not_remove_field_observations(self):
        law = {"id": "test"}
        for text in ("다음 주에 지게차 교육 일정을 공유합니다", "작업자에게 창고를 안내했습니다",
                     "비품 배치를 협의했어요", "선반을 청소하는 절차를 기록했다",
                     "위생 점검을 일정표에 기록했다", "화재가 발생하면 대응 방법을 논의했다"):
            self.assertEqual(applicable_candidates([law], text), [])
        for text in ("사다리 교육 중 발판이 흔들렸다", "신입 직원에게 주방을 안내하다가 바닥에 미끄러졌다",
                     "미끄러져 점검을 달력에 표시했다",
                     "밸브에서 가스가 새서 다음 주 점검 일정을 논의했다", "훈련이 끝난 뒤 튀김유에 불이 붙었다"):
            self.assertEqual(applicable_candidates([law], text), [law])

    def test_reference_sources_with_and_without_a_site_observation(self):
        import os
        from unittest.mock import patch
        from ai.risk_law_search.engine import Engine

        mapping = ROOT / "contracts/cards_law_mapping_v2.json"
        with patch.dict(os.environ, {"SAFET_LAW_MAPPING_V2": str(mapping)}):
            engine = Engine(ROOT / "docs/chroma", mode="keyword", tokenizer="regex",
                            as_of="2026-11-26", log=lambda *_: None)
        observations = [
            ("매장 평면도에 기기 이름을 적었지만", "냉장고 뒤 피복 벗겨진 선이 금속 선반에 닿아요", "art313:p1"),
            ("가스 밸브 사진은 제품 설명서에 있던 예시지만", "가스 냄새가 나는데 배관 밸브가 오래됐어요", "art232:p1"),
            ("통로 상태는 찍힌 사진만으로 알 수 없지만", "작업 통로 바닥에 기름이 흘러 종업원이 넘어졌다", "art3:p1"),
            ("설명서에 실린 가스 밸브 사진은 예시지만", "냉장고 뒤 피복 벗겨진 선이 금속 선반에 닿아요", "art313:p1"),
        ]
        for source, observed, expected in observations:
            with self.subTest(source=source):
                document, field = engine.analyze(text=source + " 현장에서 보니 " + observed)["units"]
                self.assertTrue(document["risks"])
                self.assertTrue(all(not risk["law_candidates"] for risk in document["risks"]))
                self.assertEqual(field["risks"][0]["law"]["id"], "law:02@20260302:" + expected)
        for text in ("주방 배치도에 설비 위치를 표시했습니다", "밸브 누출은 설명서의 예시일 뿐이다",
                     "첨부된 사진만으로는 통로 상태를 판단할 수 없습니다"):
            with self.subTest(text=text):
                self.assertEqual(applicable_candidates([{"id": "example"}], text), [])

    def test_exposed_drive_query_requires_part_and_exposure(self):
        from ai.risk_law_search.engine import card_context_terms
        term = "동력전달부 속도조절부 가공부 안전가드 미설치"
        self.assertIn(term, card_context_terms("반죽기 풀리에 덮개가 없어 노출된 상태"))
        for text in ("혼합기 벨트를 점검했다", "혼합기의 풀리는 노출되어 있지 않다", "혼합기 투입구를 청소한다"):
            self.assertNotIn(term, card_context_terms(text))

    def test_falling_load_and_damaged_wire_boundaries(self):
        from ai.law_direct_duties import object_fall_context
        self.assertTrue(object_fall_context("수레 위에 고정되지 않은 박스가 작업자 쪽으로 떨어진다"))
        for text in ("수레 위 박스를 단단히 고정했다", "선반 위 냄비가 흔들리지만 직원 쪽으로 떨어진 적이 없다"):
            self.assertFalse(object_fall_context(text))
        wire = {"id": "law:02@20260302:art313:p1", "rule":"accessible_damaged_wire"}
        self.assertEqual(applicable_candidates([wire], "피복이 손상된 케이블을 잡을 수 있다"), [wire])
        self.assertEqual(applicable_candidates([wire], "피복이 손상된 케이블을 잡을 수 없다"), [])

    def test_running_conveyor_manual_cleaning_priority(self):
        stop = {"id": "law:02@20260302:art92:p1"}
        conveyor = {"id": "law:02@20260302:art192:p0"}
        original = [conveyor, stop]
        self.assertEqual(applicable_candidates(original, "움직이는 컨베이어의 찌꺼기를 손으로 빼요"), [stop, conveyor])
        for text in ("컨베이어 아래를 지나간다", "움직이는 컨베이어의 찌꺼기를 손으로 제거하지 않는다"):
            self.assertEqual(applicable_candidates(original, text), original)

    def test_restart_after_shutdown_reorders_existing_candidates(self):
        entries = [{"id": "law:02@20260302:art92:p1"}, {"id": "law:02@20260302:art92:p2"}]
        self.assertEqual(applicable_candidates(entries, "점검 중 전원을 끈 기계를 동료가 다시 켜려고 해요"),
                         entries[::-1])
        for text in ("돌아가는 기계를 청소해요", "전원을 끈 뒤 다른 직원이 청소해요",
                     "청소가 끝난 후 전원을 끈 기계를 동료가 다시 켰어요"):
            self.assertEqual(applicable_candidates(entries, text), entries)

    def test_platform_and_mixer_require_work_exposure(self):
        examples = [
            ("unstable_work_platform", "흔들리는 발판 위에서 자재를 내려요",
             ["흔들리는 발판을 창고에 보관", "흔들리지 않는 발판 위에서 재료를 내려요",
              "흔들리는 발판 끝에 올라 아래 개구부를 봐요"]),
            ("mixer_opening_contact", "반죽기 날이 멈추기 전에 통 벽의 가루를 긁어요",
             ["반죽기가 완전히 멈춘 뒤 통 안쪽을 긁어요", "반죽기가 회전 중인데 통 바깥을 닦아요",
              "혼합기가 회전 중일 때 통 안에 손을 넣지 않아요"]),
        ]
        for rule, yes, no in examples:
            entry = {"rule": rule}
            self.assertEqual(applicable_candidates([entry], yes), [entry])
            for text in no:
                with self.subTest(rule=rule, text=text):
                    self.assertEqual(applicable_candidates([entry], text), [])

    def test_socket_exposure_and_wet_location_duty(self):
        grounding = {"id": "law:02@20260302:art302:p1"}
        breaker = {"id": "law:02@20260302:art304:p1", "rule": "washing_outlet_breaker"}
        exposure = "세척수 물줄기가 바닥의 멀티탭 쪽으로 향해요"
        self.assertEqual(applicable_candidates([grounding, breaker], exposure), [])
        self.assertEqual(applicable_candidates([grounding, breaker], "습윤장소에서 저압 기기를 사용 중인데 " + exposure), [breaker])

    def test_nearby_unrelated_activities(self):
        for title, text in [
            ("이륜차 배달", "빗길 도로에서 미끄러짐"),
            ("소형화물용 엘리베이터 점검", "수리하려고 사람이 탑승해 이동"),
            ("운반구 문 끼임", "덤웨이터 출입문에 손이 끼임"),
            ("조리실 세척", "바닥에 놓인 용기를 옮기다 손을 베임"),
            ("후드 청소", "후드를 청소하다 발판에서 떨어짐"),
            ("중량물 운반", "바닥 물기에 미끄러지거나 허리를 다칠 위험"),
        ]:
            with self.subTest(title=title):
                self.assertEqual(list(reviewed_paragraphs(dict(title=title, text=text))), [])


if __name__ == "__main__":
    unittest.main()
