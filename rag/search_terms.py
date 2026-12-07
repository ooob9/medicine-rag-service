"""
검색어 추출 (프롬프트 1)
약 + 질문 → 위키백과 검색어 목록

- 주성분 검색어는 항상 포함 (LLM이 빠뜨리거나 실패해도 코드가 보장)
- LLM 호출이 실패해도 서비스가 멈추지 않고 주성분명으로 검색한다

확인 (프로젝트 루트에서)
    python -m rag.search_terms "타이레놀" "술 마시고 먹어도 돼?"
"""
import logging
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from settings import load_settings
from rag.llm import get_chat
from rag.prompts import build_query_messages, parse_json, parse_queries

log = logging.getLogger(__name__)


def extract_search_terms(item_name, ingredients, question, cfg=None, llm=None) -> dict:
    """
    → {"queries": 전체 검색어, "ingredient_queries": 주성분 검색어,
       "raw": LLM 원문 출력, "fallback": LLM 실패 여부}
    raw는 검증·로그용이며 화면에는 보여주지 않는다
    """
    cfg = cfg or load_settings()
    max_topics = cfg["collect"]["max_topics"]
    messages = build_query_messages(item_name, ingredients, question, max_topics)

    raw, fallback = None, False
    try:
        llm = llm or get_chat("query", cfg)
        raw = llm.invoke(messages).content
    except Exception as e:   # 모델 오류여도 주성분으로는 검색되게
        log.warning("검색어 추출 LLM 호출 실패: %s", type(e).__name__)
        fallback = True

    queries = parse_queries(raw, ingredients, max_topics)

    # 개념어(topics)를 뺀 나머지 = 주성분 검색어 (수집 단계에서 '항상 색인' 판정에 사용)
    data = parse_json(raw)
    topics = set(data.get("topics") or []) if isinstance(data, dict) else set()
    ingredient_queries = [q for q in queries if q not in topics]

    return {"queries": queries, "ingredient_queries": ingredient_queries, "raw": raw, "fallback": fallback}


def _find_item(name_part):
    """확인용: data/processed/drugs.json에서 제품명으로 약 찾기"""
    import json
    cfg = load_settings()
    items = json.loads((Path(cfg["paths"]["data_dir"]) / "processed" / "drugs.json").read_text(encoding="utf-8"))
    hits = [it for it in items if name_part in it["itemName"]]
    return hits[0] if hits else None


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "타이레놀"
    question = sys.argv[2] if len(sys.argv) > 2 else "술 마시고 먹어도 돼?"

    item = _find_item(name)
    if not item:
        print(f"'{name}'이(가) 들어간 약이 선정 목록(180건)에 없습니다.")
        sys.exit(1)

    print(f"약   : {item['itemName']}")
    print(f"주성분: {', '.join(item['ingredients'])}")
    print(f"질문 : {question}\n")

    result = extract_search_terms(item["itemName"], item["ingredients"], question)
    print("[LLM 원문 출력]")
    print(result["raw"] if result["raw"] else "(호출 실패 → 주성분명으로 대체)")
    print("\n[최종 검색어]")
    for q in result["queries"]:
        print(" -", q)
