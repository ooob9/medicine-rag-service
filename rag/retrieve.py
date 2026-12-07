"""
근거 검색·병합
근거 = 선택한 약의 메타데이터 1건 (검색 없이 ID로 항상 포함)
     + 그 약으로 범위를 좁힌 외부 문서 청크 top_k개 (유사도 또는 MMR)
→ 병합 후 중복 제거, [근거 1]부터 번호를 붙일 순서대로 반환

확인 (프로젝트 루트에서)
    python -m rag.retrieve "타이레놀정500" "술 마시고 먹어도 돼?"
    python -m rag.retrieve "타이레놀정500" "술 마시고 먹어도 돼?" --top-k 3
    python -m rag.retrieve "타이레놀정500" "술 마시고 먹어도 돼?" --mmr
"""
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from settings import load_settings
from vectorstore import store
from vectorstore.schema import DOCS_COLLECTION, META_COLLECTION, meta_chunk_id


def _to_evidence(content, meta):
    return {
        "source_type": meta.get("source_type"),
        "source_label": meta.get("source_label"),
        "title": meta.get("title"),
        "url": meta.get("url"),
        "doc_id": meta.get("doc_id", meta.get("item_id")),
        "chunk_index": meta.get("chunk_index", 0),
        "content": content,
    }


def get_meta_evidence(item_id, cfg=None):
    """선택한 약의 메타데이터 청크 — 검색 없이 ID로 가져옴 (임베딩 호출 없음)"""
    col = store.get_client(cfg).get_collection(META_COLLECTION)
    got = col.get(ids=[meta_chunk_id(item_id)], include=["documents", "metadatas"])
    if not got["ids"]:
        return None
    return _to_evidence(got["documents"][0], got["metadatas"][0])


def search_doc_evidence(item_id, query, cfg=None):
    """이 약으로 수집한 외부 문서 청크만 검색 (filter: item_id)"""
    cfg = cfg or load_settings()
    if store.count(DOCS_COLLECTION, cfg) == 0:
        return []
    rt = cfg["retrieval"]
    vs = store.get_store(DOCS_COLLECTION, cfg)
    flt = {"item_id": str(item_id)}
    if rt["search_type"] == "mmr":
        found = vs.max_marginal_relevance_search(
            query, k=rt["top_k"], fetch_k=rt["mmr_fetch_k"], lambda_mult=rt["mmr_lambda"], filter=flt)
    else:
        found = vs.similarity_search(query, k=rt["top_k"], filter=flt)
    return [_to_evidence(d.page_content, d.metadata) for d in found]


def retrieve_evidence(item_id, item_name, ingredients, question, cfg=None) -> list[dict]:
    """
    메타데이터 1건 + 외부 문서 청크 → 병합·중복 제거
    검색 문장 앞에 주성분을 붙인다: "술 마시고 먹어도 돼?"만으로는 무엇에 관한 질문인지 약하기 때문
    """
    cfg = cfg or load_settings()
    query = f"{', '.join(ingredients)} {question}".strip()

    merged, seen_keys, seen_text = [], set(), set()
    meta = get_meta_evidence(item_id, cfg)
    for ev in ([meta] if meta else []) + search_doc_evidence(item_id, query, cfg):
        key = (ev["doc_id"], ev["chunk_index"])
        text = ev["content"].strip()
        if key in seen_keys or text in seen_text:   # 같은 청크 / 내용이 똑같은 청크 제거
            continue
        seen_keys.add(key)
        seen_text.add(text)
        merged.append(ev)
    return merged


if __name__ == "__main__":
    import argparse
    import json

    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("question")
    ap.add_argument("--top-k", type=int)
    ap.add_argument("--mmr", action="store_true")
    args = ap.parse_args()

    rt = {}
    if args.top_k:
        rt["top_k"] = args.top_k
    if args.mmr:
        rt["search_type"] = "mmr"
    cfg = load_settings(overrides={"retrieval": rt} if rt else None)

    items = json.loads((Path(cfg["paths"]["data_dir"]) / "processed" / "drugs.json").read_text(encoding="utf-8"))
    item = next((it for it in items if args.name in it["itemName"]), None)
    if not item:
        sys.exit(f"'{args.name}'이(가) 들어간 약이 선정 목록에 없습니다.")

    evs = retrieve_evidence(item["itemSeq"], item["itemName"], item["ingredients"], args.question, cfg)
    r = cfg["retrieval"]
    print(f"약: {item['itemName']}  |  검색 방식: {r['search_type']}, top_k={r['top_k']}")
    print(f"근거 {len(evs)}건\n")
    for n, ev in enumerate(evs, 1):
        preview = ev["content"].replace("\n", " ")[:70]
        print(f"[근거 {n}] ({ev['source_label']}) {ev['title']} #{ev['chunk_index']}")
        print(f"         {preview}…")
