"""Paired end-to-end evaluation. Gold items: id,text,has_legal_basis,acceptable_law_ids.
null basis = unscored. IDs must use the same chunk ID namespace as the APIs.
First risk of first input unit by default; optional target_card_id selects a specific risk.
"""
import argparse
import json
import math
import time
from pathlib import Path
from urllib.request import Request,urlopen


def predict(url, case, version):
    payload={k:case[k] for k in ("text","voice_text","machines","photos") if k in case}
    start=time.perf_counter()
    with urlopen(Request(url,json.dumps(payload).encode(),{"Content-Type":"application/json"}),timeout=60) as r:
        data=json.load(r)
    elapsed=(time.perf_counter()-start)*1000
    actual_version=data.get("rule",{}).get("law_mapping_version",1)
    if actual_version!=version:
        raise ValueError(f"예상 매핑 버전 {version}, API 실제 버전 {actual_version}: {url}")
    return data["units"], elapsed


def selected_ids(units, target):
    risks = [r for unit in units if not target.get("unit_id") or unit.get("unit_id")==target["unit_id"]
             for r in unit["risks"]]
    ids = target.get("acceptable_card_ids") or ([target["target_card_id"]] if target.get("target_card_id") else [])
    risk = next((r for r in risks if not ids or r["card_id"] in ids), None)
    if risk is None:
        return None
    candidates = risk.get("law_candidates")
    if candidates is None:
        candidates = [risk["law"]] if risk.get("law") else []
    return [c["id"] for c in candidates[:3]]


def exact_p(b,c):
    n=b+c
    return min(1,2*sum(math.comb(n,k) for k in range(min(b,c)+1))/2**n)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("gold",type=Path);p.add_argument("--v1",required=True);p.add_argument("--v2",required=True)
    p.add_argument("--report",type=Path,required=True)
    p.add_argument("--historical-a", action="store_true",
                   help="Check that the original A cohort and its published counts reproduce.")
    a=p.parse_args()
    if a.v1==a.v2:p.error("서로 다른 버전의 /api/analyze 주소가 필요합니다.")
    obj=json.loads(a.gold.read_text(encoding="utf-8-sig"))
    cases=obj if isinstance(obj,list) else obj["items"]
    if not cases or len({x["id"] for x in cases})!=len(cases):raise ValueError("empty or duplicate gold IDs")
    positives=[];negatives=[];timings={k:[] for k in ("v1","v2")}; detail=[]
    for i,case in enumerate(cases):
        units = {}
        for k in (("v1","v2") if i%2==0 else ("v2","v1")):
            units[k],ms=predict(getattr(a,k),case,1 if k=='v1' else 2)
            timings[k].append(ms)
        targets = case.get("risks", [case])
        for pos,target in enumerate(targets):
            label=target["has_legal_basis"]; gold=target["acceptable_law_ids"]
            if type(label) not in (bool,type(None)) or not isinstance(gold,list) or not all(isinstance(s,str) and s for s in gold) or (label is not None and bool(gold)!=label):
                raise ValueError((case["id"],pos))
            if "risks" in case and not (target.get("acceptable_card_ids") or target.get("target_card_id")):
                raise ValueError("복수 위험 평가에는 위험별 정답 카드 ID가 필요합니다.")
            runs={k:selected_ids(units[k],target) for k in units}
            detail.append(dict(id=case["id"],risk_index=pos,basis=label,expected=gold,**runs))
            if "risks" in case and runs["v1"] is None:
                continue  # original A did not find this risk: outside the paired law cohort
            if "risks" in case and runs["v2"] is None:
                raise ValueError(f"{case['id']} 위험 {pos}: 검색 카드가 바뀌어 법령만 짝비교할 수 없습니다.")
            pred=[runs[k] or [] for k in ("v1","v2")]
            if label is True:
                positives.append([(bool(set(v[:1])&set(gold)),bool(set(v)&set(gold))) for v in pred])
            if label is False:
                negatives.append([bool(v) for v in pred])
    if not positives or not negatives:raise ValueError("positive and no-basis cases required")
    if a.historical_a:
        observed = (len(cases), len(positives), len(negatives),
                    sum(pair[0][0] for pair in positives), sum(pair[0] for pair in negatives))
        if observed != (160, 99, 38, 40, 25):
            raise ValueError(f"발표 당시 A의 문항·분모·정답·오부착 건수가 다릅니다: {observed}")
    lines=["# 법령 매칭 비교",f"입력 {len(cases)} · 위험 평가 행 {len(detail)} · 정답 있음 {len(positives)} · 근거 없음 {len(negatives)} · 미채점 {len(detail)-len(positives)-len(negatives)}","","| 지표 | v1 | v2 |","|---|---:|---:|"]
    for name,rows in [("Top-1",[[s[0] for s in r] for r in positives]),("Top-3",[[s[1] for s in r] for r in positives]),("불필요 부착",negatives)]:
        nums=[sum(r[i] for r in rows) for i in (0,1)]
        lines.append("| "+name+" | "+" | ".join(f"{n}/{len(rows)} ({n/len(rows):.1%})" for n in nums)+" |")
    lines.append("| P95 (ms) | "+" | ".join(f"{sorted(v)[math.ceil(.95*len(v))-1]:.1f}" for v in timings.values())+" |")
    b=sum(v[0][0] and not v[1][0] for v in positives);c=sum(v[1][0] and not v[0][0] for v in positives)
    lines+=["",f"Top-1 양측 exact McNemar p={exact_p(b,c):.5f} (정답→오답 {b}, 오답→정답 {c})."]
    report="\n".join(lines);print(report);a.report.write_text(report,encoding="utf8")
    a.report.with_suffix(".cases.json").write_text(json.dumps(detail,ensure_ascii=False,indent=2),encoding="utf8")


if __name__=="__main__":main()
