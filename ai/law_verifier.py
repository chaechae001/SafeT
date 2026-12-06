"""Offline OpenAI-compatible EXAONE client. Missing or malformed output aborts the build."""
import json
import os
import re
from urllib.request import Request, urlopen


def ask(endpoint, model, instruction, data, schema=None):
    body = {"model": model, "temperature": 0, "response_format": {"type": "json_object"}, "messages": [
        {"role": "system", "content": instruction + " JSON 객체 하나만 반환한다."},
        {"role": "user", "content": json.dumps(data, ensure_ascii=False)}]}
    if schema:
        body["max_tokens"] = 192
        body["response_format"] = {"type":"json_schema", "json_schema":{
            "name":"law_decisions","strict":True,"schema":schema}}
    req = Request(endpoint, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urlopen(req, timeout=float(os.environ.get("SAFET_VERIFIER_TIMEOUT", "300"))) as response:
        choice = json.load(response)["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ValueError("검증기 출력이 잘렸습니다.")
        content = choice["message"]["content"]
    return json.loads(content)


def verify(endpoint, model, card, unit):
    # Select an existing source sentence by ID to avoid transcription errors.
    passages = {f"S{i}": t.strip() for i,t in enumerate(
        re.split(r"\n+|(?<=[.!?])\s+", unit["quote"]), 1) if t.strip()}
    if not passages:
        return None
    prompt = ('당신은 법령 검색 후보 검토자다. 카드에 명시된 작업과 대상에 직접 적용되는 의무를 '
              '근거 문장에서 확인할 수 있으면 {"decision":"DIRECT","evidence_id":"실제 문장 ID"}를 출력한다. '
              '원문을 다시 쓰지 않는다. 불확실·대상 불일치·일반 정의·벌칙이면 {"decision":"NO_LAW"}를 출력한다. '
              '예: 자동차용 소화기 조항 + 주방 튀김은 NO_LAW. 같은 대상 차종의 소유자에게 소화기 설치를 요구하는 문장이 '
              'S2에 있고 해당 차량의 설치 점검 카드라면 DIRECT, evidence_id는 S2다.')
    result = ask(endpoint, model, prompt, {"card": card, "passages": passages, "heading":unit["heading"]})
    if result.get("decision") == "NO_LAW":
        return None
    key = result.get("evidence_id")
    if result.get("decision") != "DIRECT" or not isinstance(key,str) or key not in passages:
        raise ValueError("검증기가 유효한 원문 문장 ID를 선택하지 않았습니다.")
    return passages[key]

def verify_ranked(endpoint, model, query, ranked):
    """Check up to ten shortlisted articles together, preserving reranker order."""
    if not ranked:
        return []
    passages = {}
    for i, (unit, _) in enumerate(ranked):
        sentences = re.split(r"\n+|(?<=[.!?])\s+", unit["quote"])
        for j, sentence in enumerate(sentences):
            if sentence.strip():
                passages[f"D{i}S{j}"] = sentence.strip()
    prompt = (
        '각 자료를 독립적으로 확인하라. 위험카드의 대상과 작업에 직접 적용되는 명시적 의무만 선택한다. '
        '차량용 소화기 의무는 주방 튀김에 적용되지 않는다. 정의, 일반 주의나 추측은 제외한다. '
        '의무 주체가 다른 경우, 작업량·설비·가동 상태 등 필수 조건이 확인되지 않은 경우는 제외한다. '
        '직접 적용되는 자료별로 근거 문장 ID를 한 개씩 반환한다. '
        '응답 형식 {"direct":["D0S1"]}. 근거가 없으면 {"direct":[]}.')
    request = {"risk": query, "headings": [u["heading"] for u,_ in ranked], "sentences": passages}
    # Bound the verifier context. A long article must not displace evidence for another.
    if len(json.dumps(request, ensure_ascii=False)) > 5500 and len(ranked) > 1:
        half = len(ranked)//2
        lhs = verify_ranked(endpoint, model, query, ranked[:half])
        return (lhs + (verify_ranked(endpoint, model, query, ranked[half:]) if len(lhs)<3 else []))[:3]
    schema = {"type":"object","properties":{"direct":{"type":"array","items":{
        "type":"string","enum":list(passages)}}},"required":["direct"],"additionalProperties":False}
    reply = ask(endpoint, model, prompt, request, schema)
    keys = reply.get("direct")
    if not isinstance(keys, list) or not all(isinstance(k,str) and k in passages for k in keys):
        # Validate the same shortlist individually if the batch response was malformed.
        verified = [verify(endpoint, model, query, u) for u, _ in ranked]
    else:
        verified = [next((passages[k] for k in keys if k.startswith(f"D{i}S")), None)
                    for i in range(len(ranked))]
    return [dict(id=u["id"], article_title=u["article_title"], summary=quote, score=float(score))
            for (u, score), quote in zip(ranked, verified) if quote][:3]
