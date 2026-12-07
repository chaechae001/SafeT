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
