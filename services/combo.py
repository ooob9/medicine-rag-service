"""
특화 기능: 💊 같이 먹어도 될까?
- 성분이 겹치는지는 코드가 메타데이터로 확정 (LLM에 맡기지 않음)
- LLM은 그 결과를 근거와 함께 설명만 한다
- 새로 수집하지 않고, 이미 색인된 메타데이터와 위키 청크만 근거로 쓴다 (외부 호출 최소화)
"""
import logging
from collections import defaultdict

from settings import load_settings
from data_prep.domain_text import with_disclaimer
from rag.llm import get_chat
from rag.prompts import build_combo_messages, extract_citations
from rag.retrieve import _to_evidence, get_meta_evidence
from vectorstore import store
from vectorstore.schema import DOCS_COLLECTION

log = logging.getLogger(__name__)


def find_overlaps(items) -> dict:
    """{주성분: [그 성분을 가진 약 이름, ...]} — 2개 이상 약에 있는 성분만"""
    owners = defaultdict(list)
    for it in items:
        for ing in it["ingredients"]:
            owners[ing].append(it["item_name"])
    return {ing: names for ing, names in owners.items() if len(names) >= 2}


def _doc_evidence(items, overlaps, cfg):
    if store.count(DOCS_COLLECTION, cfg) == 0:
        return []
    ids = [it["item_id"] for it in items]
    ingredients = list(overlaps) or [i for it in items for i in it["ingredients"]]
    query = " ".join(ingredients) + " 함께 복용 과다 복용 상호작용"
    try:
        found = store.get_store(DOCS_COLLECTION, cfg).similarity_search(
            query, k=cfg["retrieval"]["top_k"], filter={"item_id": {"$in": ids}})
    except Exception:
        log.exception("성분 중복 근거 검색 실패")
        return []
    return [_to_evidence(d.page_content, d.metadata) for d in found]


def check_combination(items, cfg=None) -> dict:
    """→ {"overlaps", "answer", "cited", "error"}"""
    cfg = cfg or load_settings()
    overlaps = find_overlaps(items)

    evidence, seen = [], set()
    metas = [get_meta_evidence(it["item_id"], cfg) for it in items]
    for ev in [m for m in metas if m] + _doc_evidence(items, overlaps, cfg):
        key = (ev["doc_id"], ev["chunk_index"])   # 여러 약이 같은 위키 문서를 가졌을 때 한 번만
        if key not in seen:
            seen.add(key)
            evidence.append(ev)

    try:
        raw = get_chat("answer", cfg).invoke(build_combo_messages(items, overlaps, evidence)).content.strip()
    except Exception:
        log.exception("성분 중복 설명 생성 실패")
        return {"overlaps": overlaps, "answer": "", "cited": [], "error": True}

    cited = [{"n": n, **evidence[n - 1]} for n in extract_citations(raw, len(evidence))]
    return {"overlaps": overlaps, "answer": with_disclaimer(raw), "cited": cited, "error": False}
