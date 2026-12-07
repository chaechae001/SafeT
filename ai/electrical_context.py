"""Electrical exposure cues shared by card retrieval and law applicability."""
import re


def damaged_wiring(text):
    damaged = re.search(r"(?:절연(?:피복)?|피복).{0,8}(?:벗겨|벗어|손상|갈라|찢어)|(?:노출된|벗겨진)\s*(?:전선|도체)", text)
    return bool(damaged and re.search(r"전선|전원선|케이블|코드|배선|피복.{0,12}선", text)
                and not re.search(r"벗겨지지|손상(?:되지|이\s*없)|손상이?\s*없는|교체\s*완료|보수\s*완료", text))


def water_at_outlet(text):
    water = r"(?:물줄기|세척수|물청소|물(?:이|을))"
    outlet = r"(?:멀티탭|콘센트|플러그)"
    directed = re.search(water + r".{0,22}" + outlet + r"(?:\s*쪽|에|을|를|으로).{0,12}(?:향|닿|튀|뿌|젖)", text)
    splashed = re.search(outlet + r"(?:에|으로).{0,10}" + water + r".{0,6}(?:닿|튀|뿌|흘)", text)
    return bool((directed or splashed) and not re.search(r"향하지|닿지|튀지|뿌리지|반대\s*(?:쪽|방향)", text))
