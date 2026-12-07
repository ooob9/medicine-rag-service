"""
질문 전 문서 준비: 수집 → 청킹·색인 → 수집 기록
색인까지 성공한 뒤에만 '수집 완료'로 기록해서, 실패한 문서가 영영 색인되지 않는 일을 막는다

확인 (프로젝트 루트에서, 두 번 실행해 보기)
    python -m rag.prepare "타이레놀정500" "술 마시고 먹어도 돼?"
"""
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from settings import load_settings
from data_prep.collect_docs import collect_documents, mark_collected
from vectorstore.doc_index import index_documents, item_doc_titles


def prepare_documents(item_id, item_name, ingredients, question, cfg=None) -> dict:
    """
    → {"status": "collected" | "cached" | "no_results" | "wiki_error",
       "new_titles": 이번에 색인한 문서 제목, "chunks": 이번에 저장한 청크 수,
       "all_titles": 이 약으로 색인된 전체 문서 제목, "candidates": 후보 선별 결과}
    """
    cfg = cfg or load_settings()
    res = collect_documents(item_id, item_name, ingredients, question, cfg)

    chunks = 0
    if res["status"] == "collected":
        chunks = index_documents(item_id, item_name, res["docs"], cfg)
    if res["status"] in ("collected", "no_results"):
        # 문서가 없던 검색어도 기록 → 같은 질문에 다시 검색하지 않음
        mark_collected(item_id, {
            q: [d["doc_id"] for d in res["docs"] if d["query"] == q] for q in res["new_queries"]
        }, cfg)

    return {
        "status": res["status"],
        "new_titles": [d["title"] for d in res["docs"]],
        "chunks": chunks,
        "all_titles": item_doc_titles(item_id, cfg),
        "candidates": res["candidates"],
    }


if __name__ == "__main__":
    import json
    name = sys.argv[1] if len(sys.argv) > 1 else "타이레놀정500"
    question = sys.argv[2] if len(sys.argv) > 2 else "술 마시고 먹어도 돼?"
    cfg = load_settings()
    items = json.loads((Path(cfg["paths"]["data_dir"]) / "processed" / "drugs.json").read_text(encoding="utf-8"))
    item = next((it for it in items if name in it["itemName"]), None)
    if not item:
        sys.exit(f"'{name}'이(가) 들어간 약이 선정 목록에 없습니다.")

    r = prepare_documents(item["itemSeq"], item["itemName"], item["ingredients"], question, cfg)
    print(f"약: {item['itemName']}")
    print(f"[상태] {r['status']}")
    if r["status"] == "cached":
        print("  ✓ 이미 수집된 검색어라 외부 호출 없이 넘어감")
    print(f"[이번에 색인] {r['new_titles'] or '없음'} — 청크 {r['chunks']}개")
    print(f"[이 약의 전체 문서] {r['all_titles']}")
