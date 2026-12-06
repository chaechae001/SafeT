"""Run from repo root: python -m ai.build_card_law_mapping --help"""
import argparse
import hashlib
import json
import math
import os
from collections import Counter
from pathlib import Path

import subprocess
import sys
import gc
from ai.law_verifier import ask, verify_ranked
from ai.risk_law_search.cards import load_cards
from ai.risk_law_search.laws import load_laws
from ai.risk_law_search.law_kure import Encoder, chunk_text
from ai.risk_law_search.textindex import make_tokenizer

ROOT = Path(__file__).resolve().parents[1]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def enrich(units, cache, args):
    cache.mkdir(parents=True, exist_ok=True)
    for u in units:
        path = cache / (digest([u, args.model, "rich-v1"]) + ".json")
        if path.exists():
            data = json.loads(path.read_text(encoding="utf8"))
        else:
            data = ask(args.endpoint, args.model, '조문 검색 보조 문구를 작성한다. 음식점에 직접 적용 가능한 기기 이름 tags 배열(없으면 [])과 적용 상황 examples 배열 3개를 출력한다. 적용 범위를 확대하지 않는다. 음식점과 무관하면 원래 분야의 예를 쓴다.', chunk_text(u))
            if not isinstance(data["tags"], list) or not isinstance(data["examples"], list) or len(data["examples"]) != 3 or not all(isinstance(t,str) and t.strip() for t in data["tags"]+data["examples"]):
                raise ValueError(u["id"])
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
        yield data


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=Path, default=ROOT/"docs/chroma")
    p.add_argument("--as-of", required=True)
    p.add_argument("--endpoint", required=True, help="local EXAONE chat/completions endpoint")
    p.add_argument("--model", default="EXAONE-3.5-7.8B-Instruct")
    p.add_argument("--threshold", required=True, type=float, help="development-set raw reranker logit cutoff")
    p.add_argument("--cache", required=True, type=Path)
    p.add_argument("--out", type=Path, default=ROOT/"contracts/cards_law_mapping_v2.json")
    p.add_argument("--law-db",type=Path,help="normalized public law units (prepare_law_data schema)")
    p.add_argument("--risk-cards",type=Path,help="normalized risk cards (prepare_law_data schema)")
    p.add_argument("--source-only", action="store_true",
                   help="Use original law text without generated examples for the first comparison")
    p.add_argument("--stage", choices=["all","rank","verify"], default="all")
    a = p.parse_args()
    if a.stage == "all":
        for stage in ("rank", "verify"):
            subprocess.run([sys.executable, "-m", "ai.build_card_law_mapping", *sys.argv[1:], "--stage",stage],check=True)
        return
    docs, units = load_laws(a.data)
    units = [u for u in units if not u["effective_from"] or u["effective_from"] <= a.as_of]
    cards, meta = load_cards(a.data/"risk_card_data.md")
    cards = [c for c in cards if c["kind"] in ("checklist","case")]
    if a.law_db:
        imported=json.loads(a.law_db.read_text(encoding="utf-8-sig"))
        if {u["id"]:u for u in units}!={u["id"]:u for u in imported}:
            raise ValueError("법령 원문과 입력 JSON 버전 불일치")
        units=imported
    if a.risk_cards:
        imported=json.loads(a.risk_cards.read_text(encoding="utf-8-sig"))
        if {c["id"]:c for c in cards}!={c["id"]:c for c in imported}:
            raise ValueError("위험카드와 입력 JSON 버전 불일치")
        cards=imported
    supplement = ROOT/"ai/risk_law_search/vehicle_fire_card.jsonl"
    if supplement.exists():
        cards.extend(load_cards(supplement)[0])
    a.cache.mkdir(parents=True, exist_ok=True)
    ids = [c["id"] for c in cards]
    if len(set(ids)) != len(ids):
        raise ValueError("중복 위험카드 ID")
    if not math.isfinite(a.threshold):
        raise ValueError("유한한 임계치가 필요합니다.")
    rich = ([{"tags": [], "examples": []} for _ in units] if a.source_only
            else list(enrich(units, a.cache, a)))
    texts = [chunk_text(u)+" "+" ".join(x["tags"]+x["examples"]) for u,x in zip(units,rich)]
    signature = digest([texts,cards,a.as_of, a.threshold, Path(__file__).read_bytes().hex()])
    rankings = a.cache / ("rank-" + signature)
    rankings.mkdir(exist_ok=True)
    if a.stage == "rank":
        import numpy as np
        from sentence_transformers import CrossEncoder
        import torch
        encoder = Encoder()
        vecfile = a.cache/(digest(["KURE-v1",texts])+".npy")
        if not vecfile.exists():
            np.save(vecfile,encoder(texts))
        vectors = np.load(vecfile)
        queries = [" ".join([c["title"],c["text"],*c["machine_names"],*c["measures"]]) for c in cards]
        qvecs = encoder(queries)
        del encoder
        gc.collect()
        tokenize = make_tokenizer("kiwi")
        terms = [Counter(tokenize(t)) for t in texts]
        df = Counter(w for d in terms for w in d); n=len(terms)
        avg = sum(t.total() for t in terms)/n
        norms = [1.2*(0.25+0.75*t.total()/avg) for t in terms]
        ce = CrossEncoder("BAAI/bge-reranker-v2-m3")
        # Request raw logits explicitly; sigmoid values require a different cutoff scale.
        import inspect
        activation = "activation_fn" if "activation_fn" in inspect.signature(ce.predict).parameters else "activation_fct"
        for pos_card, (c,query) in enumerate(zip(cards,queries)):
            path = rankings / (digest(c) + ".json")
            if path.is_file():
                continue
            tokens = set(tokenize(query))
            bm = [sum(math.log1p((n-df[w]+.5)/(df[w]+.5))*t[w]*2.2/(t[w]+norm) for w in tokens if w in t) for t,norm in zip(terms,norms)]
            ranks = Counter()
            for scores in (vectors @ qvecs[pos_card],bm):
                for pos,i in enumerate(np.argsort(-np.asarray(scores),kind="stable")[:100],1):
                    tags = rich[i]["tags"]
                    if tags and c["machine_names"] and not set(tags).intersection(c["machine_names"]):
                        continue
                    ranks[int(i)] += 1/(60+pos)
            ten = [i for i,_ in ranks.most_common(10)]
            raw = ce.predict([(query,chunk_text(units[i])) for i in ten], **{activation:torch.nn.Identity()}) if ten else []
            scores = [{"id":units[i]["id"], "score":float(score)} for score,i in sorted(zip(raw,ten),reverse=True)]
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(scores),encoding="utf8")
            os.replace(tmp,path)
            print(f"rank {pos_card+1}/{len(cards)}",flush=True)
        return
    checkpoints = a.cache / ("verified-" + digest([signature,a.endpoint,a.model,Path(__file__).with_name("law_verifier.py").read_bytes().hex()]))
    checkpoints.mkdir(exist_ok=True)
    by_id = {u["id"]:u for u in units}
    results = {}
    for pos_card, c in enumerate(cards):
        key = digest(c) + ".json"
        checkpoint = checkpoints / key
        if checkpoint.is_file():
            results[c["id"]] = json.loads(checkpoint.read_text(encoding="utf8"))
            continue
        scores = json.loads((rankings/key).read_text(encoding="utf8"))
        ranked = [(by_id[x["id"]],x["score"]) for x in scores if x["score"]>=a.threshold]
        query = " ".join([c["title"],c["text"],*c["machine_names"],*c["measures"]])
        selected = verify_ranked(a.endpoint,a.model,query,ranked)
        row = dict(status="MATCH" if selected else "NO_LAW", candidates=selected)
        tmp = checkpoint.with_suffix(".tmp")
        tmp.write_text(json.dumps(row,ensure_ascii=False),encoding="utf8")
        os.replace(tmp,checkpoint)
        results[c["id"]] = row
        print(f"verified {pos_card+1}/{len(cards)}: {len(selected)}",flush=True)
    out=dict(source_only=a.source_only, version=2,as_of=a.as_of,supplement_hash=(hashlib.sha256(supplement.read_bytes()).hexdigest() if supplement.exists() else None),source_hashes=[d["sha256"] for d in docs],card_hash=meta["sha256"],threshold=a.threshold,cards=results)
    from ai.law_scope import apply_scope
    apply_scope(out, cards)
    from ai.law_direct_duties import apply_reviewed_duties
    apply_reviewed_duties(out, cards, units)
    tmp=a.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf8")
    os.replace(tmp,a.out)


if __name__=="__main__":
    main()
