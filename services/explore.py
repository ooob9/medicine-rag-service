"""
조건 기반 항목 탐색
1. drug_meta에서 조건과 비슷한 약 후보 candidate_k개 (유사도 검색)
2. LLM이 후보 텍스트를 읽고 조건을 모두 만족하는 약만 선별 (부정 조건 처리)
"""
import logging

from settings import load_settings
from rag.llm import get_chat
from rag.prompts import build_explore_messages, parse_explore
from services.catalog import _split
from vectorstore import store
from vectorstore.schema import META_COLLECTION

log = logging.getLogger(__name__)


def explore(condition, cfg=None) -> dict:
    """→ {"results": [{item_id, item_name, category, ingredients, url, reason}], "n_candidates", "error"}"""
    cfg = cfg or load_settings()
    ex = cfg["explore"]

    found = store.get_store(META_COLLECTION, cfg).similarity_search(condition, k=ex["candidate_k"])
    candidates = [{"text": d.page_content, "meta": d.metadata} for d in found]
    if not candidates:
        return {"results": [], "n_candidates": 0, "error": False}

    try:
        raw = get_chat("select", cfg).invoke(
            build_explore_messages(condition, candidates, ex["max_results"])).content
    except Exception:
        log.exception("조건 탐색 선별 실패")
        return {"results": [], "n_candidates": len(candidates), "error": True}

    results = []
    for row in parse_explore(raw, len(candidates), ex["max_results"]):
        m = candidates[row["index"]]["meta"]
        results.append({
            "item_id": m["item_id"], "item_name": m.get("item_name", ""),
            "category": m.get("category", ""), "ingredients": _split(m.get("ingredients")),
            "url": m.get("url", ""), "reason": row["reason"],
        })
    return {"results": results, "n_candidates": len(candidates), "error": False}
