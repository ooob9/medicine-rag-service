"""
외부 문서 수집 (프롬프트 2) + 수집 기록

흐름
  1. 프롬프트 1로 검색어 추출 (rag.search_terms)
  2. 이 약에서 이미 수집한 검색어는 건너뜀
  3. 검색어마다 위키 후보 수집 (주성분 검색어는 제목으로 직접 찾기도 함)
  4. 프롬프트 2로 후보 선별 — 제목과 요약만 보여줌 (본문 받기 전에 버림)
  5. 선택된 문서만 본문 수집. 주성분 문서는 선별·길이 규칙과 관계없이 항상 포함

저장
  data/cache/wiki_pages.json   위키 본문 (pageid별) — 다른 약에서 같은 문서가 필요하면 재사용
  data/cache/collect_log.json  약별로 수집·색인을 끝낸 검색어 → 문서 ID
                               (색인까지 끝난 뒤 mark_collected로 기록 — 11단계)

확인 (프로젝트 루트에서)
    python -m data_prep.collect_docs "타이레놀" "술 마시고 먹어도 돼?"
"""
import json
import logging
import sys
from datetime import date
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from settings import load_settings
from data_prep import wiki_client
from rag.llm import get_chat
from rag.prompts import build_select_messages, forced_indices, parse_selection
from rag.search_terms import extract_search_terms
from vectorstore.schema import wiki_doc_id

log = logging.getLogger(__name__)


# ── 캐시 파일 ──
def _cache_dir(cfg):
    path = Path(cfg["paths"]["cache_dir"])
    path.mkdir(parents=True, exist_ok=True)
    return path


def _load(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def collected_queries(item_id, cfg=None) -> dict:
    """이 약에서 수집·색인을 끝낸 {검색어: [문서 ID, ...]}"""
    cfg = cfg or load_settings()
    return _load(_cache_dir(cfg) / "collect_log.json").get(str(item_id), {})


def mark_collected(item_id, query_to_doc_ids: dict, cfg=None):
    """색인까지 끝난 뒤 호출. 문서가 없던 검색어도 기록해서 다시 검색하지 않는다"""
    cfg = cfg or load_settings()
    path = _cache_dir(cfg) / "collect_log.json"
    data = _load(path)
    data.setdefault(str(item_id), {}).update(query_to_doc_ids)
    _save(path, data)


def _get_page(pageid, page_cache, cfg):
    key = str(pageid)
    if key not in page_cache:
        page = wiki_client.fetch_page(pageid, cfg)
        page["fetched_at"] = date.today().isoformat()
        page_cache[key] = page
    return page_cache[key]


# ── 수집 ──
def collect_documents(item_id, item_name, ingredients, question, cfg=None, llm=None) -> dict:
    """
    → {
        "status": "collected" | "cached" | "no_results" | "wiki_error",
        "queries": 전체 검색어, "new_queries": 이번에 새로 수집한 검색어,
        "candidates": [{"title", "query", "selected", "reason"}]  (검증 4.2용),
        "docs": [{"doc_id", "pageid", "title", "url", "text", "query", "forced"}],
      }
    """
    cfg = cfg or load_settings()
    c = cfg["collect"]

    terms = extract_search_terms(item_name, ingredients, question, cfg)
    queries, ingr_queries = terms["queries"], terms["ingredient_queries"]

    done = collected_queries(item_id, cfg)
    new_queries = [q for q in queries if q not in done]
    result = {"status": "cached", "queries": queries, "new_queries": new_queries,
              "candidates": [], "docs": []}
    if not new_queries:
        return result   # 모두 이미 수집함

    # 3. 후보 모으기 (이 약에서 이미 수집한 문서는 제외)
    already = {d for ids in done.values() for d in ids}
    candidates, seen = [], set()
    try:
        for q in new_queries:
            hits = []
            if q in ingr_queries:
                exact = wiki_client.lookup_title(q, cfg)
                if exact:
                    hits.append(exact)
            hits += wiki_client.search(q, c["candidates_per_query"], cfg)
            for h in hits:
                if h["pageid"] in seen or wiki_doc_id(h["pageid"]) in already:
                    continue
                seen.add(h["pageid"])
                candidates.append({**h, "query": q})
    except wiki_client.WikiError as e:
        log.warning("위키 검색 실패: %s", e)
        result["status"] = "wiki_error"
        return result

    if not candidates:
        result["status"] = "no_results"
        return result

    # 4. 선별 (제목 + 요약만)
    forced = set(forced_indices(candidates, ingr_queries))
    raw = None
    try:
        llm = llm or get_chat("select", cfg)
        messages = build_select_messages(item_name, ingredients, question, candidates, c["max_select"])
        raw = llm.invoke(messages).content
    except Exception as e:
        log.warning("후보 선별 LLM 호출 실패: %s", type(e).__name__)   # 실패해도 주성분 문서는 남는다
    picked = parse_selection(raw, candidates, ingr_queries, c["max_select"])

    # 5. 선택된 문서만 본문 수집
    page_cache_path = _cache_dir(cfg) / "wiki_pages.json"
    page_cache = _load(page_cache_path)
    docs, reasons = [], {}
    try:
        for i in picked:
            cand = candidates[i]
            page = _get_page(cand["pageid"], page_cache, cfg)
            is_forced = i in forced
            if not is_forced and len(page["text"]) < c["min_doc_chars"]:
                reasons[i] = f"본문이 짧음 ({len(page['text'])}자)"
                continue
            docs.append({
                "doc_id": wiki_doc_id(page["pageid"]),
                "pageid": page["pageid"],
                "title": page["title"],
                "url": page["url"],
                "text": page["text"],
                "query": cand["query"],
                "forced": is_forced,
            })
    except wiki_client.WikiError as e:
        log.warning("위키 본문 수집 실패: %s", e)
        if not docs:
            result["status"] = "wiki_error"
            return result
    finally:
        _save(page_cache_path, page_cache)

    picked_set, doc_pageids = set(picked), {d["pageid"] for d in docs}
    for i, cand in enumerate(candidates):
        if cand["pageid"] in doc_pageids:
            reason = "주성분 문서 (항상 포함)" if i in forced else "선별됨"
        else:
            reason = reasons.get(i, "선별되지 않음" if i not in picked_set else "수집 실패")
        result["candidates"].append({
            "title": cand["title"], "query": cand["query"],
            "selected": cand["pageid"] in doc_pageids, "reason": reason,
        })

    result.update(status="collected", docs=docs)
    return result


def _find_item(name_part, cfg):
    items = json.loads((Path(cfg["paths"]["data_dir"]) / "processed" / "drugs.json").read_text(encoding="utf-8"))
    return next((it for it in items if name_part in it["itemName"]), None)


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "타이레놀"
    question = sys.argv[2] if len(sys.argv) > 2 else "술 마시고 먹어도 돼?"
    cfg = load_settings()

    item = _find_item(name, cfg)
    if not item:
        print(f"'{name}'이(가) 들어간 약이 선정 목록에 없습니다.")
        sys.exit(1)
    print(f"약: {item['itemName']}  /  주성분: {', '.join(item['ingredients'])}")
    print(f"질문: {question}\n")

    res = collect_documents(item["itemSeq"], item["itemName"], item["ingredients"], question, cfg)
    print(f"[상태] {res['status']}")
    print(f"[검색어] {res['queries']}")
    print(f"[새로 수집할 검색어] {res['new_queries']}\n")

    print("[후보]  ✓ 색인 대상  ✗ 버림")
    for cnd in res["candidates"]:
        mark = "✓" if cnd["selected"] else "✗"
        print(f"  {mark} {cnd['title']:<20} (검색어: {cnd['query']}) — {cnd['reason']}")

    print(f"\n[수집된 문서 {len(res['docs'])}건]")
    for d in res["docs"]:
        print(f"  - {d['title']} | {len(d['text'])}자 | {d['url']}")
