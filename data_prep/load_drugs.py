"""
메타데이터 적재
설계 문서: docs/02_항목텍스트.md

1. e약은요 전체 수집 (data/raw/easy_all.json 에 저장, 있으면 재사용)
2. 품목기준코드 중복 제거
3. 필수 필드(효능·사용법·주의사항) 있는 약만 + 분류 부여
4. 분류별 후보만 허가정보 상세 조회 (data/raw/details.json 에 저장, 이미 받은 건 재사용)
5. 조인 실패·허가 취소·주성분 개수 범위 밖 제외
6. 분류별 상한, 전체 목표 건수에 맞춰 선정
7. 항목 텍스트 구성 → data/processed/drugs.json

실행 (프로젝트 루트에서)
    python -m data_prep.load_drugs            # 저장된 원본이 있으면 재사용
    python -m data_prep.load_drugs --refresh  # e약은요 전체를 다시 받기
"""
import argparse
import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

if __package__ in (None, ""):   # 실행 버튼으로 파일을 직접 실행한 경우에도 import 되게
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from settings import load_settings
from data_prep import mfds_api
from data_prep.item_text import (
    build_item_text, classify, clean_text, parse_ingredients, parse_ingredients_eng,
)

REQUIRED_FIELDS = ["efcyQesitm", "useMethodQesitm", "atpnQesitm"]
KEEP_FIELDS = [
    "itemSeq", "itemName", "entpName", "efcyQesitm", "useMethodQesitm", "atpnWarnQesitm",
    "atpnQesitm", "intrcQesitm", "seQesitm", "depositMethodQesitm", "updateDe",
]
CANDIDATE_FACTOR = 2   # 분류별 상한의 몇 배까지 상세 조회할지 (뒤 단계 탈락 대비)


# ── 1. e약은요 전체 수집 ──
def fetch_all_easy(raw_path: Path, refresh: bool, interval: float, retries: int):
    if raw_path.exists() and not refresh:
        items = json.loads(raw_path.read_text(encoding="utf-8"))
        print(f"[1] 저장된 e약은요 원본 사용: {len(items)}건 ({raw_path.name})")
        return items

    first, total = mfds_api.fetch_easy_page(1, retries)
    pages = math.ceil(total / mfds_api.PAGE_SIZE)
    items = list(first)
    print(f"[1] e약은요 전체 {total}건, {pages}페이지 수집 시작")
    for page in range(2, pages + 1):
        time.sleep(interval)
        page_items, _ = mfds_api.fetch_easy_page(page, retries)
        items.extend(page_items)
        print(f"    {page}/{pages} 페이지 ({len(items)}건)", end="\r")
    print()

    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    print(f"    저장: {raw_path}")
    return items


# ── 2~3. 중복 제거, 필수 필드, 분류 ──
def dedupe(items):
    seen = {}
    for it in items:
        seen.setdefault(str(it.get("itemSeq")), it)
    return list(seen.values())


def prefilter(items):
    kept = []
    for it in items:
        if all(clean_text(it.get(f)) for f in REQUIRED_FIELDS):
            it = {k: it.get(k) for k in KEEP_FIELDS}
            it["itemSeq"] = str(it["itemSeq"])
            it["category"] = classify(it["efcyQesitm"], it["itemName"])
            kept.append(it)
    return kept


def is_must(item, must_include):
    return any(name in item["itemName"] for name in must_include)


def pick_candidates(items, per_category, factor, must_include):
    """
    필수 포함 제품을 맨 앞에, 그다음 분류별로 최근 갱신된 약부터 (상한 × factor)개씩 후보로
    """
    must = [it for it in items if is_must(it, must_include)]
    by_cat = defaultdict(list)
    for it in items:
        if not is_must(it, must_include):
            by_cat[it["category"]].append(it)
    candidates = list(must)
    for cat, group in by_cat.items():
        group.sort(key=lambda x: re.sub(r"\D", "", str(x.get("updateDe") or "")), reverse=True)
        candidates.extend(group[: per_category * factor])
    return candidates


# ── 4. 허가정보 상세 (캐시) ──
def fetch_details(candidates, cache_path: Path, interval: float, retries: int):
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    todo = [c["itemSeq"] for c in candidates if c["itemSeq"] not in cache]
    print(f"[4] 허가정보 상세: 후보 {len(candidates)}건 중 새로 조회 {len(todo)}건 (나머지는 저장본 사용)")

    failed = 0
    for i, seq in enumerate(todo, 1):
        try:
            cache[seq] = mfds_api.fetch_detail(seq, retries)   # 없으면 None 저장 → 다시 조회 안 함
        except mfds_api.ApiError as e:
            failed += 1
            print(f"\n    조회 실패 {seq}: {e}")
        if i % 20 == 0 or i == len(todo):
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            print(f"    {i}/{len(todo)}", end="\r")
        time.sleep(interval)
    if todo:
        print()
    if failed:
        print(f"    실패 {failed}건은 저장하지 않았으니 다시 실행하면 재시도합니다.")
    return cache


# ── 5~6. 조인, 제외 규칙, 분류별 선정 ──
def build_items(candidates, details, max_ingredients, per_category, target, must_include):
    accepted = defaultdict(list)
    must_items = []
    rejected = Counter()

    for it in candidates:
        cat = it["category"]
        must = is_must(it, must_include)
        if not must and len(accepted[cat]) >= per_category:
            continue
        dtl = details.get(it["itemSeq"])
        if not dtl:
            rejected["허가정보 조인 실패"] += 1
            continue
        if dtl.get("CANCEL_DATE"):
            rejected["허가 취소"] += 1
            continue
        originals, normalized = parse_ingredients(dtl.get("MAIN_ITEM_INGR"))
        if not 1 <= len(normalized) <= max_ingredients:
            rejected[f"주성분 개수 범위 밖 (1~{max_ingredients})"] += 1
            continue

        item = {
            **it,
            "ingredients_raw": originals,
            "ingredients": normalized,
            "ingredients_eng": parse_ingredients_eng(dtl.get("MAIN_INGR_ENG")),
        }
        item["text"] = build_item_text(item)
        (must_items if must else accepted[cat]).append(item)

    # 필수 포함 제품 먼저, 나머지는 분류를 번갈아 가며 목표 건수까지 (한 분류에 몰리지 않게)
    selected, idx = list(must_items), 0
    while len(selected) < target and any(idx < len(v) for v in accepted.values()):
        for group in accepted.values():
            if idx < len(group) and len(selected) < target:
                selected.append(group[idx])
        idx += 1
    return selected, rejected


def report(selected, rejected, must_include):
    print(f"\n[결과] 선정 {len(selected)}건")
    musts = [it["itemName"] for it in selected if is_must(it, must_include)]
    print(f"  필수 포함 제품 {len(musts)}건:", ", ".join(musts) or "없음")
    missing = [n for n in must_include if not any(n in m for m in musts)]
    if missing:
        print("  ! 필수 포함인데 선정되지 않은 이름:", ", ".join(missing))
    print("  분류별:", dict(Counter(it["category"] for it in selected).most_common()))
    print("  제외 사유:", dict(rejected) or "없음")

    ingr_count = Counter(i for it in selected for i in it["ingredients"])
    shared = {k: v for k, v in ingr_count.items() if v >= 2}
    print(f"  두 제품 이상이 함께 가진 주성분: {len(shared)}종")
    print("   ", dict(Counter(shared).most_common(10)))

    print("\n[예시] 첫 번째 항목 텍스트")
    print(selected[0]["text"] if selected else "(없음)")


def main():
    parser = argparse.ArgumentParser(description="의약품 메타데이터 적재")
    parser.add_argument("--refresh", action="store_true", help="e약은요 전체를 다시 받기")
    args = parser.parse_args()

    cfg = load_settings()
    data_dir = Path(cfg["paths"]["data_dir"])
    items_cfg, collect_cfg = cfg["items"], cfg["collect"]
    interval = 0.1                     # 공공데이터포털 호출 간격
    retries = collect_cfg["max_retries"]

    raw = fetch_all_easy(data_dir / "raw" / "easy_all.json", args.refresh, interval, retries)

    unique = dedupe(raw)
    print(f"[2] 중복 제거: {len(raw)} → {len(unique)}건")

    filtered = prefilter(unique)
    print(f"[3] 필수 필드 보유: {len(filtered)}건, 분류별 {dict(Counter(i['category'] for i in filtered))}")

    must_include = items_cfg.get("must_include", [])
    candidates = pick_candidates(filtered, items_cfg["per_category_limit"], CANDIDATE_FACTOR, must_include)
    details = fetch_details(candidates, data_dir / "raw" / "details.json", interval, retries)

    selected, rejected = build_items(
        candidates, details,
        items_cfg["max_ingredients"], items_cfg["per_category_limit"], items_cfg["target_count"],
        must_include,
    )

    out = data_dir / "processed" / "drugs.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(selected, ensure_ascii=False, indent=2), encoding="utf-8")
    report(selected, rejected, must_include)
    print(f"\n저장: {out}")


if __name__ == "__main__":
    main()
