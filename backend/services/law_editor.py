import json
import hashlib
import logging
import os
from datetime import date
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from services.auth import AuthError
from ai.risk_law_search.laws import load_laws

ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def corpus():
    return {u["id"]: u for u in load_laws(ROOT/"docs/chroma")[1]}


def view(u):
    return {k:u[k] for k in ("id","law_name","locator","article_title","quote","effective_from")}


@lru_cache(maxsize=2)
def _draft_mapping(path, modified_ns, card_modified_ns, supplement_modified_ns):
    from ai.risk_law_search.cards import load_cards
    folder = ROOT / "docs/chroma"
    docs, _ = load_laws(folder)
    cards, meta = load_cards(folder / "risk_card_data.md")
    ids = {c["id"] for c in cards if c["kind"] in ("checklist", "case")}
    extra = ROOT / "ai/risk_law_search/vehicle_fire_card.jsonl"
    extra_hash = None
    if extra.exists():
        ids.update(c["id"] for c in load_cards(extra)[0])
        extra_hash = hashlib.sha256(extra.read_bytes()).hexdigest()
    bundle = json.loads(Path(path).read_text(encoding="utf8"))
    if (bundle["version"] != 2 or bundle["source_hashes"] != [d["sha256"] for d in docs]
            or bundle["card_hash"] != meta["sha256"] or bundle.get("supplement_hash") != extra_hash
            or set(bundle["cards"]) != ids):
        raise ValueError("법령 추천표와 원본 버전이 다릅니다.")
    return bundle

def add_draft_recommendations(item, eval_date):
    """Offer a current shortlist on an editable saved draft; preserve its recorded default."""
    path = os.getenv("SAFET_LAW_MAPPING_V2")
    if not path:
        return
    state = item.get("catalog") or {}
    rls = state.get("risk_law") or {}
    card = (item.get("authoring") or {}).get("search_card") or rls.get("card") or {}
    if not card.get("card_id"):
        return
    try:
        card_source = ROOT / "docs/chroma/risk_card_data.md"
        supplement = ROOT / "ai/risk_law_search/vehicle_fire_card.jsonl"
        bundle = _draft_mapping(path, Path(path).stat().st_mtime_ns, card_source.stat().st_mtime_ns,
                                supplement.stat().st_mtime_ns if supplement.exists() else None)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        logging.getLogger(__name__).warning("법령 추천표를 사용할 수 없습니다: %s", exc)
        item["law_reference"] = dict(reference(item), candidates=[])
        return
    if bundle["as_of"] > eval_date:
        return
    from ai.risk_law_search.engine import Engine
    row = bundle["cards"].get(card["card_id"])
    if row is None:
        return
    candidates = []
    from ai.law_direct_duties import applicable_candidates
    law_input = card.get("law_input_text") or card.get("input_text") or ""
    for candidate in applicable_candidates(row["candidates"], law_input):
        unit = corpus()[candidate["id"]]
        if (not card.get("low_confidence") and
                not Engine.vehicle_scope_mismatch(unit["article_title"], law_input)):
            candidates.append(dict(view(unit), summary=candidate["summary"], score=candidate["score"]))
    old = item.get("law_reference") or rls.get("law") or {}
    item["law_reference"] = dict(old, candidates=candidates, recommendation_version=2)


def reference(item):
    return item.get("law_reference") or ((item.get("catalog") or {}).get("risk_law") or {}).get("law") or {}


def choices(item):
    ref = reference(item)
    candidates = ref.get("candidates", [ref["candidate"]] if ref.get("candidate") else [])
    return [c for c in candidates if c and c.get("id")][:3]


def write(db,no,item,revision,email,value,law_id=None):
    original = reference(item).get("candidate") or {}
    candidates = choices(item)
    candidate_ids = [c["id"] for c in candidates]
    if law_id:
        kind = "recommendation" if law_id in candidate_ids else "catalog_selection"
    else:
        kind = "manual" if value else "reset"
    params=dict(n=no,i=item["id"],r=revision,old=item.get("manual_law") or "",new=value,
                law=law_id, original=original.get("id"),
                kind=kind, candidates=json.dumps(candidate_ids),email=email)
    selected = view(corpus()[law_id]) if law_id else None
    params["selected"] = json.dumps(selected, ensure_ascii=False)
    db.execute(text("UPDATE eval_dtl SET catalog_state=JSON_SET(COALESCE(catalog_state,'{}'),"
                    "'$.manual_law',:new,'$.selected_law',JSON_EXTRACT(:selected,'$')) "
                    "WHERE eval_no=:n AND eval_dtl_no=:i"),params)
    try:
        db.execute(text("INSERT INTO law_feedback_logs(eval_no,item_id,revision,previous_text,edited_text,selected_law_id,candidate_ids,edited_by,original_law_id,edit_kind) VALUES (:n,:i,:r,:old,:new,:law,:candidates,:email,:original,:kind)"),params)
    except DBAPIError as exc:
        if exc.orig.args and exc.orig.args[0] in (1054, 1146):
            raise AuthError(503, 'LAW_HISTORY_UNAVAILABLE', '법령 수정 이력 저장소를 준비 중이에요. 변경 사항은 저장되지 않았습니다.') from exc
        raise
