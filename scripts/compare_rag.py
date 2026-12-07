"""
RAG 사용 전후 답변 비교
같은 질문을 근거 없이 한 번, RAG로 한 번 답하게 해서 docs/rag_compare.md에 나란히 저장

    python -m scripts.compare_rag
"""
import sys
from datetime import date
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag.graph import graph
from rag.llm import get_chat
from services.catalog import list_items

# 근거 없이 답하면 틀리기 쉬운 대표 질문 (docs/01_도메인.md)
QUESTIONS = [
    ("타이레놀정500", "타이레놀콜드-에스정이랑 같이 먹어도 돼?"),
    ("우먼스타이레놀", "이 약에는 무슨 성분이 들어 있어?"),
    ("어린이타이레놀산", "몇 살부터 먹을 수 있어?"),
    ("겔포스현탁액", "주성분은 뭐고 어떻게 작용해?"),
    ("게보린정", "술 마시고 먹어도 돼?"),
    ("타이레놀정500", "이 약 한 통에 몇 알 들어 있어?"),   # 근거에 없는 질문
]

NO_RAG_SYSTEM = "너는 일반의약품 정보를 안내하는 도우미야. 한국어로 핵심부터 간결하게 답한다."


def main():
    items = list_items()
    llm = get_chat("answer")
    rows, blocks = [], []

    for n, (name, q) in enumerate(QUESTIONS, 1):
        item = next((it for it in items if name in it["item_name"]), None)
        if not item:
            print(f"건너뜀: '{name}'이(가) 색인에 없습니다.")
            continue
        print(f"[{n}/{len(QUESTIONS)}] {item['item_name']} — {q}")

        plain = llm.invoke([("system", NO_RAG_SYSTEM), ("user", f"{item['item_name']}: {q}")]).content.strip()
        out = graph.invoke({"item_id": item["item_id"], "item_name": item["item_name"],
                            "ingredients": item["ingredients"], "question": q})
        cited = out.get("cited", [])
        cites = "\n".join(f"- [근거 {c['n']}] {c['title']} · {c['source_label']} · {c['url']}" for c in cited) or "- 인용된 근거 없음"

        rows.append(f"| {n} | {item['item_name']} | {q} | 없음 | {len(cited)}건 |")
        blocks.append(f"""### 질문 {n}. {item['item_name']} — {q}

**RAG 없이**

{plain}

**RAG 사용**

{out.get('answer_raw', '')}

{cites}

| 기준 | RAG 없이 | RAG 사용 |
|---|---|---|
| 근거 제시 | 없음 | {len(cited)}건 |
""")

    doc = f"""# RAG 사용 전후 답변 비교

생성일: {date.today().isoformat()} · 생성 스크립트: `python -m scripts.compare_rag`

같은 질문을 근거 없이 한 번(같은 모델, 같은 역할), RAG로 한 번 답하게 해 나란히 비교한다.
RAG 답변의 근거는 식약처 원문 링크로 바로 확인할 수 있다.

## 요약

| # | 약 | 질문 | 근거(RAG 없이) | 근거(RAG) |
|---|---|---|---|---|
{chr(10).join(rows)}

## 질문별 결과

{chr(10).join(blocks)}"""
    out_path = Path(__file__).resolve().parents[1] / "docs" / "rag_compare.md"
    out_path.write_text(doc, encoding="utf-8")
    print(f"\n저장: {out_path}")


if __name__ == "__main__":
    main()
