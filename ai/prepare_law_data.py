"""Export normalized local public law units and searchable cards for review or offline builds."""
import argparse
import json
from pathlib import Path
from ai.risk_law_search.laws import load_laws
from ai.risk_law_search.cards import load_cards

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--as-of",required=True)
    a=p.parse_args()
    docs,units=load_laws(a.data)
    cards,meta=load_cards(a.data/"risk_card_data.md")
    a.out.mkdir(parents=True,exist_ok=True)
    for name,items in [("law_db",[u for u in units if not u["effective_from"] or u["effective_from"]<=a.as_of]),
                       ("risk_cards",[c for c in cards if c["kind"] in ("checklist","case")])]:
        (a.out/(name+".json")).write_text(json.dumps(items,ensure_ascii=False),encoding="utf8")
        print(name,len(items))

if __name__=="__main__":main()
