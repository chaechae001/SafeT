"""입력 기반 평가 파이프라인을 기존 평가표 API와 저장 구조에 연결한다."""
import copy
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from functools import lru_cache
from sqlalchemy import text

from services.auth import AuthError
from services import catalog_ai, rag_retrieval

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from ai.assessment_authoring.pipeline import run_pipeline
from ai.assessment_authoring.detection_adapter import photo_detector_source
from ai.assessment_authoring.input_adapter import build_context as adapt_input
from ai.assessment_authoring.contracts import load_catalog
from ai.assessment_authoring.evidence_qualification import qualify_direct_evidence
from ai.assessment_authoring.live_text_check import build_messages, request_json, output_budget, complete_json, model_response_format
from ai.assessment_authoring.retrieval_adapter import _positive

SOURCE = 'authoring_rag_v1'
# 입력이 모델 길이를 넘을 때 후보를 반씩 나누는 최대 단계. 평가표 1건의 EXAONE 생성은 최대 2**2=4회, 토큰 확인은 최대 7회.
MAX_SPLIT_DEPTH = 2

# 2026-11-25 사용자 지시: 입력 기반 행의 현재·예상 위험도도 신규 평가표 정책(FOOD-3LEVEL-1.2)으로 판정한다.
# 근거 추출·계약 검사는 v1 계약(1.1 카탈로그)을 그대로 쓰고, 등급만 1.2 시나리오로 다시 계산한다.
FOOD = {s['id']: s for s in json.loads((ROOT / 'contracts/catalog_risk/catalog-food-3level-1.2.json')
                                       .read_text(encoding='utf-8'))['scenarios']}


def food_result(scenario_id, credited):
    """1.2 시나리오로 계산. 1.2에 없는 1.1 조치 ID(예: FRY-C4)는 계산에서 뺀다."""
    from domain.risk_policy import evaluate
    s = FOOD[scenario_id]
    return evaluate(s, set(credited) & {c['id'] for c in s['controls']}, answered=True)


def regrade(row):
    """저장할 행(복사본)의 등급·근거 문장을 1.2 결과로 바꾼다."""
    result = food_result(row['scenario_id'], {e['control_id'] for e in row['current_controls']})
    old = '‘' + row['grade'] + '’입니다.'
    row['rationale'] = row['rationale'].replace(old, '‘' + result['grade'] + '’입니다(' + result['policy_version'] + ').')
    row.update(grade=result['grade'], control_band=result['control_band'], severity=result['severity'],
               policy_version=result['policy_version'])
    return row


def projected_signal(item, plans, keep, credited=None):
    """체크한 개선대책(문구 → 기준 조치 ID)을 현재 근거에 더해 1.2 예상 위험도를 계산한다. 계획이 없으면 N."""
    row = item['authoring']['row']
    by_text = {c['text']: c['control_id'] for c in row['improvement_candidates']}
    planned = {by_text[a.text] for a in plans if a.checked and a.text in by_text}
    current = ({e['control_id'] for e in row['current_controls']}
               if credited is None else set(credited))
    if keep == 'Y':
        return food_result(row['scenario_id'], current)['signal']
    if not planned:
        return 'N'
    return food_result(row['scenario_id'], current | planned)['signal']


def hybrid_model_dir():
    return os.getenv('SAFET_AUTHORING_E5_MODEL_DIR', '').strip()


@lru_cache(maxsize=1)
def hybrid_ranker(model_dir):
    from ai.assessment_authoring.hybrid_frontdoor import HybridFrontDoor
    return HybridFrontDoor(ROOT, model_dir, load_catalog())


def prepare_hybrid():
    model_dir = hybrid_model_dir()
    if not (enabled() and model_dir):
        return
    try:
        if not Path(model_dir).is_dir():
            raise ValueError('E5 로컬 모델 폴더가 없습니다.')
        hybrid_ranker(model_dir)
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        raise RuntimeError('E5를 시작할 수 없습니다. 백엔드 패키지와 SAFET_AUTHORING_E5_MODEL_DIR를 확인하세요.') from exc


LINK_FILE = '261116_RAG_기기위험요인링크_v2_DR.jsonl'
RAG_LINKS = {'EQ_FRYER:burn': ['FRY'], 'EQ_FRYER:slip': ['ENV']}
SIGNALS = {'상': 'R', '중': 'Y', '하': 'G'}


def enabled():
    return os.getenv('SAFET_ASSESSMENT_MODE') == SOURCE


def qualified_candidates(ids, k=None):
    # 사진 탐지·입력 기기 전체를 검색한다. 조회 API의 10개 상한은 여기 적용하지 않는다.
    response = rag_retrieval.candidates(ids, k=k, max_equipment=None)
    try:
        root = rag_retrieval.data_dir()
        manifest = json.loads((root / 'MANIFEST.json').read_text(encoding='utf-8'))
        hashes = {f['file']: f['sha256'] for f in manifest['files']}
        if LINK_FILE not in manifest['roles']['retrieval']:
            raise ValueError('not retrieval data')
        raw = (root / LINK_FILE).read_bytes()
        if hashlib.sha256(raw).hexdigest() != hashes[LINK_FILE]:
            raise ValueError('link hash mismatch')
        links = [json.loads(line) for line in raw.decode('utf-8').splitlines() if line.strip()]
        qualified, excluded = qualify_direct_evidence(response, links)
        qualified['excluded_links'] = excluded
        qualified['links_sha256'] = hashes[LINK_FILE]
        from ai.assessment_authoring.reference_expansion import expand
        return expand(qualified, os.getenv("SAFET_RAG_CONTEXT_DIR"))
    except (OSError, ValueError, KeyError, TypeError):
        raise AuthError(503, 'RAG_LINKS_INVALID', '검색 근거 연결 파일의 구성·무결성을 확인해 주세요.') from None


def build_context(context):
    if context.get('catalog_ids'):
        raise AuthError(422, 'AUTHORING_INPUT_UNSUPPORTED', '작업 설명, 음성 전사문 또는 사진을 사용해 주세요.')
    # 등록 기기 전체를 검색 후보로 추가하면 기존 텍스트 평가의 범위가 달라진다.
    observed_context = {**context, 'machines': []}
    bundle = adapt_input(observed_context)
    if '_photo_cache' in observed_context:
        context['_photo_cache'] = observed_context['_photo_cache']
    work = '\n'.join(m['text'] for m in bundle['media'] if m['kind'] in ('text', 'voice_transcript'))
    if _positive(work, '튀김기') and 'EQ_FRYER' not in bundle['equipment_ids']:
        bundle['equipment_ids'].append('EQ_FRYER')
    return bundle


def cached_photos(db, email, work_no, photos):
    cache = db.execute(text("""
        SELECT JSON_EXTRACT(authoring_snapshot, '$.photo_cache')
        FROM eval_mst
        WHERE email=:email AND work_no=:work AND del_yn='N' AND generation_source=:source
          AND JSON_VALUE(authoring_snapshot, '$.photo_cache.fingerprint')=:fingerprint
          AND JSON_VALUE(authoring_snapshot, '$.photo_cache.detector_source')=:detector
        ORDER BY eval_no DESC LIMIT 1
    """), dict(email=email, work=work_no, source=SOURCE,
               fingerprint=catalog_ai.photo_fingerprint(photos), detector=photo_detector_source())).scalar()
    return json.loads(cache) if cache else None


def extract(context, retrieval, snapshot, evidence, depth=0):
    base = catalog_ai.gateway_url()
    _, model, _ = catalog_ai.configuration()
    catalog_ai.model_headers()  # 관문 인증 설정 검사
    if not base:
        raise AuthError(503, 'AI_UNCONFIGURED', '입력 기반 평가의 AI 관문을 설정해 주세요.')
    messages = build_messages(context, retrieval, snapshot, evidence)
    hybrid = bool(hybrid_model_dir())
    if hybrid:
        from ai.assessment_authoring.hybrid_frontdoor import strengthen_generation_prompt
        strengthen_generation_prompt(messages)
    key = os.getenv('SAFET_AI_API_KEY', '')
    from ai.assessment_authoring.extraction_adapter import check_batch_output, ExtractionError, merge_scenario_duplicates
    batch_ids = [row['scenario_id'] for row in retrieval['candidates']]
    catalog = {scenario['id']: scenario for scenario in snapshot['scenarios']}

    def validate(decoded):
        return check_batch_output(decoded, context, batch_ids, catalog)

    try:
        count = request_json(base, key, '/tokenize', dict(model=model, messages=messages, add_generation_prompt=True))['count']
        try:
            budget = output_budget(count)
        except ValueError:
            if len(batch_ids) < 2 or depth >= MAX_SPLIT_DEPTH:
                raise
            # E5는 후보를 한 번에 보내 입력이 모델 길이(4096)를 넘을 수 있다. 넘을 때만 반씩 나눠 보낸다.
            half = len(batch_ids) // 2
            parts = [extract(context, dict(retrieval, candidates=rows), snapshot,
                             {row['scenario_id']: evidence[row['scenario_id']] for row in rows if row['scenario_id'] in evidence},
                             depth + 1)
                     for rows in (retrieval['candidates'][:half], retrieval['candidates'][half:])]
            return dict(parts[0], candidates=parts[0]['candidates'] + parts[1]['candidates'],
                        unmatched_risks=parts[0].get('unmatched_risks', []) + parts[1].get('unmatched_risks', []))
        payload = dict(model=model, messages=messages, temperature=0, max_tokens=budget,
                       response_format=model_response_format(context, retrieval, snapshot))

        def send(body):
            return request_json(base, key, '/v1/chat/completions', body)

        if hybrid:
            from ai.assessment_authoring.fryer_work import add_confirmed_work
            from ai.assessment_authoring.mechanism_evidence import filter_candidates

            # 후보를 한 번에 보내 응답이 길다. 길이 제한 재시도(PR #60)를 같은 방식으로 쓴다.
            checked = complete_json(send, payload, context,
                                    validate=lambda decoded: validate(merge_scenario_duplicates(decoded)))
            return validate(add_confirmed_work(context, filter_candidates(checked), batch_ids))
        checked = complete_json(send, payload, context, validate=validate)
        # A fryer document can suggest a passage hazard, but only the user's work can establish exposure.
        from ai.assessment_authoring.retrieval_adapter import text_candidates
        checked['candidates'] = [candidate for candidate in checked['candidates']
            if candidate['scenario_id'] != 'ENV' or not evidence.get('ENV')
            or any('ENV' in text_candidates({'id': quote['media_id'], 'text': quote['statement']}, [])[0]
                   for quote in candidate['evidence'])]
        return checked
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, IndexError, ExtractionError):
        raise AuthError(502, 'AUTHORING_MODEL_FAILED', '모델 응답을 완료하지 못했어요. 입력을 유지하고 다시 시도해 주세요.') from None


def negation_judge():
    """SAFET_NEGATION_JUDGE=exaone일 때만 불확실한 미사용 진술을 관문 모델로 확인한다(기본 꺼짐).

    모델 판정은 형태소 규칙의 잠정 판정과 같을 때만 확정하고, 호출 실패·불일치는 작업 미확인으로 둔다.
    """
    if os.getenv('SAFET_NEGATION_JUDGE', '').strip() != 'exaone':
        return None
    base = catalog_ai.gateway_url()
    _, model, _ = catalog_ai.configuration()
    if not base or not model:
        return None
    from ai.assessment_authoring.negation_judge import exaone_judge
    return exaone_judge(base, os.getenv('SAFET_AI_API_KEY', ''), model)


def generate(scenarios, context, *, allow_empty=False):
    snapshot = load_catalog()
    byid = {s['id']:s for s in scenarios}
    if byid != {s['id']:s for s in snapshot['scenarios']}:
        raise AuthError(503, 'AUTHORING_CATALOG_MISMATCH', 'DB 기준과 파이프라인 기준 버전이 일치하지 않습니다.')
    try:
        bundle = build_context(context)
        model_dir = hybrid_model_dir()
        enricher = None
        if model_dir:
            from ai.assessment_authoring.fryer_work import enrich
            ranker = hybrid_ranker(model_dir)
            def enricher(prepared, retrieval, trace):
                enrich(prepared, retrieval, trace, ranker)
        out = run_pipeline(
            bundle, build_context=lambda prepared: prepared, extract_analysis=None,
            catalog_snapshot=snapshot, rag_provider=qualified_candidates, rag_links=RAG_LINKS,
            extract_with_evidence=extract,
            batch_size=len(snapshot['scenarios']) if model_dir else 1,
            negation_judge=None if model_dir else negation_judge(), candidate_enricher=enricher,
        )
    except ValueError:
        raise AuthError(502, 'AUTHORING_RESPONSE_INVALID', '분석 근거 검증에 실패했어요. 평가표는 생성하지 않았습니다.') from None
    core = out['assessment']['core']
    if not (allow_empty or out['assessment']['rows'] or core['review_candidates'] or core['unmatched_risks']):
        raise AuthError(422, 'AUTHORING_NO_RESULT', '현재 기준으로 연결할 수 있는 위험 항목이 없습니다.')
    reports = {a['scenario_id']:a for a in out['analysis']['candidates']}
    trace = out['retrieval_trace']
    rag = trace['rag_response'] or {}
    stamp = dict(model=os.getenv('SAFET_AI_MODEL'), generated_at=datetime.now(timezone.utc).isoformat(),
        assessment_mode='input_based', result_status=core['result_status'],
        base_policy_version=core['base_policy_version'], review_candidates=core['review_candidates'],
        unmatched_risks=core['unmatched_risks'], decision_policy_version=core['decision_policy_version'],
        retrieval_mode=trace['retrieval_mode'], data_version=rag.get('data_version'),
        index_sha256=rag.get('index_sha256'), links_sha256=rag.get('links_sha256'),
        excluded_links=rag.get('excluded_links', []),
        context_version=rag.get('context_version'), context_sha256=rag.get('context_sha256'))
    items = []
    for row in out['assessment']['rows']:
        row = regrade(copy.deepcopy(row))
        scenario = byid[row['scenario_id']]
        supported = {e['control_id'] for e in row['current_controls']}
        current = [c['current_text'] for c in scenario['controls'] if c['id'] in supported]
        controls = FOOD[row['scenario_id']]['controls']
        choices = sorted(controls, key=lambda c: (c['id'] not in supported, not c['critical']))[:3]
        # Keep original evidence intact when it cannot fit in three editable choices.
        options = {}
        if supported <= {c['id'] for c in choices}:
            options = {c['current_text']: c['id'] for c in choices}
            current = list(options)
        items.append(dict(job=scenario['task'][:100], title=scenario['title'][:200], type=scenario['event'][:50],
            cause=row['risk'][:500], signal=SIGNALS[row['grade']], reason=row['rationale'][:500], curr=current,
            plans=[c['text'] for c in row['improvement_candidates']],
            authoring=dict(**stamp, control_options=options, row=row, analysis=reports[row['scenario_id']])))
    return SOURCE, items, stamp


def initialize(db, item_id, snapshot, law_reference=None):
    state = {'authoring': snapshot}
    if law_reference is not None:
        state['risk_law'] = {'law': law_reference}
    db.execute(text('UPDATE eval_dtl SET catalog_state=:s WHERE eval_dtl_no=:n'),
        {'s':json.dumps(state, ensure_ascii=False), 'n':item_id})
    options = snapshot.get('control_options')
    if options:
        supported = {e['control_id'] for e in snapshot['row']['current_controls']}
        for label, cid in options.items():
            if cid in supported:
                db.execute(text("UPDATE eval_action SET check_yn='Y' WHERE eval_dtl_no=:n AND action_type='C' AND action_text=:label"), {'n':item_id,'label':label})
        return
    db.execute(text("UPDATE eval_action SET check_yn='Y' WHERE eval_dtl_no=:n AND action_type='C'"), {'n':item_id})


def enrich(item, state):
    if not state or 'authoring' not in state:
        return
    snapshot = copy.deepcopy(state['authoring'])
    from ai.assessment_authoring.explanations import document_summaries
    snapshot['row'].setdefault('document_summaries', document_summaries(snapshot['row']['document_evidence']))
    item.pop('catalog', None)
    item['work_review'] = state.get('work_review')
    item['work_reviewed'] = bool(item['work_review'])
    item['assessment_mode'] = 'input_based'
    item['authoring'] = snapshot
    item['reason'] = item['reason'] or snapshot['row']['rationale']
    item['document_evidence'] = snapshot['row']['document_evidence']
    if 'risk_law' in state:
        item['law_reference'] = state['risk_law']['law']


def selected_controls(original, edit):
    options = original['authoring'].get('control_options')
    if not options:
        protect_current(original, edit)
        return None
    expected = [(a['id'], a['text']) for a in original['curr']]
    if [(a.id, a.text) for a in edit.curr] != expected or (edit.none and any(a.checked for a in edit.curr)):
        raise AuthError(400, 'INVALID_ACTION', '현재 조치 선택을 다시 확인해 주세요.')
    selected = {a.text for a in edit.curr if a.checked}
    if not selected.issubset(options):
        raise AuthError(400, 'INVALID_ACTION', '기준 조치와 연결되지 않은 선택이 있습니다.')
    return {options[label] for label in selected}


def protect_current(original, edit):
    expected = [{k:a[k] for k in ('id','text','checked')} for a in original['curr']]
    if ([a.model_dump() for a in edit.curr] != expected or edit.none != original['none'] or edit.controls_reviewed):
        raise AuthError(400, 'AUTHORING_CURRENT_IMMUTABLE', '입력에서 분석한 현재 조치와 위험도는 이 화면에서 변경할 수 없습니다.')
