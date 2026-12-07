"""
특화 기능: 🔁 같은 성분 제품
메타데이터의 주성분을 코드로 비교 — 근거는 각 제품의 식약처 성분표 (LLM·API 호출 없음)
"""


def find_same(item, items):
    """→ (주성분이 완전히 같은 제품, 일부 겹치는 제품[겹치는 성분 많은 순])"""
    base = set(item["ingredients"])
    exact, partial = [], []
    for other in items:
        if other["item_id"] == item["item_id"]:
            continue
        common = base & set(other["ingredients"])
        if not common:
            continue
        entry = {**other, "common": sorted(common)}
        (exact if set(other["ingredients"]) == base else partial).append(entry)
    partial.sort(key=lambda x: -len(x["common"]))
    return exact, partial
