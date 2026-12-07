"""
LangGraph RAG 파이프라인
    START → retrieve → generate → END

retrieve : 문서 준비(수집·색인, 이미 했으면 건너뜀) + 근거 검색·병합
generate : 답변 생성 프롬프트(프롬프트 3)로 근거만 사용해 답변

확인 (프로젝트 루트에서)
    python -m rag.graph "타이레놀정500" "술 마시고 먹어도 돼?"
    python -m rag.graph --show-graph            # 그래프 구조만 출력 (검증 4.3)
"""
import logging
import sys
from pathlib import Path
from typing import TypedDict

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langgraph.graph import END, START, StateGraph

from settings import load_settings
from data_prep.domain_text import CAUTION_MESSAGE, needs_caution, with_disclaimer
from rag.llm import get_chat
from rag.prepare import prepare_documents
from rag.prompts import build_answer_messages, extract_citations
from rag.retrieve import retrieve_evidence

log = logging.getLogger(__name__)

NO_EVIDENCE_ANSWER = "제공된 문서에서 확인되지 않습니다. 이 약의 정보가 색인되어 있는지 확인해 주세요."
ERROR_ANSWER = "답변을 만드는 중 일시적인 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."


class RAGState(TypedDict, total=False):
    # 입력
    item_id: str
    item_name: str
    ingredients: list[str]
    question: str
    # retrieve 결과
    prep: dict            # 수집 상태, 새로 색인한 문서 등 (화면 진행 상태용)
    evidence: list[dict]  # [근거 1]부터 번호 순서
    # generate 결과
    answer_raw: str       # LLM 원문 ([근거 N] 추출용)
    answer: str           # 화면 표시용 (경고 + 답변 + 면책 문구)
    caution: bool         # 위험 질문 여부
    error: bool
    cited: list[dict]     # 답변에 실제로 인용된 근거만 (번호 n은 본문의 [근거 n]과 같음)


def retrieve_node(state: RAGState) -> dict:
    cfg = load_settings()
    prep = prepare_documents(state["item_id"], state["item_name"], state["ingredients"], state["question"], cfg)
    evidence = retrieve_evidence(state["item_id"], state["item_name"], state["ingredients"], state["question"], cfg)
    return {"prep": prep, "evidence": evidence}


def generate_node(state: RAGState) -> dict:
    """
    - 근거가 하나도 없으면 LLM을 부르지 않고 '확인되지 않음'으로 답한다 (추측 금지)
    - 위험 질문이면 답변 위에 경고, 모든 답변 끝에 면책 문구 — 프롬프트가 아니라 코드로 붙임
    - 오류가 나도 화면에는 짧은 안내만, 자세한 내용은 로그로
    """
    evidence = state.get("evidence") or []
    caution = needs_caution(state["question"])
    error = False

    if not evidence:
        raw = NO_EVIDENCE_ANSWER
    else:
        try:
            llm = get_chat("answer")
            raw = llm.invoke(build_answer_messages(evidence, state["question"])).content.strip()
        except Exception:
            log.exception("답변 생성 실패")
            raw, error = ERROR_ANSWER, True

    # 본문의 [근거 N] → 실제로 인용된 근거만 남김 (번호는 본문과 같게 유지)
    nums = [] if error or not evidence else extract_citations(raw, len(evidence))
    cited = [{"n": n, **evidence[n - 1]} for n in nums]

    body = f"⚠️ {CAUTION_MESSAGE}\n\n{raw}" if caution and not error else raw
    return {
        "cited": cited,
        "answer_raw": raw,
        "answer": body if error else with_disclaimer(body),
        "caution": caution,
        "error": error,
    }


NO_CITATION_MESSAGE = "답변에 인용된 근거가 없습니다."


def format_citations(cited) -> str:
    """근거 목록 텍스트 (CLI 확인용, 화면은 같은 데이터로 따로 그림)"""
    if not cited:
        return NO_CITATION_MESSAGE
    lines = [f"답변에 사용한 근거 {len(cited)}건"]
    for c in cited:
        lines.append(f"  [근거 {c['n']}] {c['title']} · {c['source_label']} · {c['url']}")
    return "\n".join(lines)


def build_graph():
    g = StateGraph(RAGState)
    g.add_node("retrieve", retrieve_node)
    g.add_node("generate", generate_node)
    g.add_edge(START, "retrieve")
    g.add_edge("retrieve", "generate")
    g.add_edge("generate", END)
    return g.compile()


graph = build_graph()


if __name__ == "__main__":
    import json

    if "--show-graph" in sys.argv:
        print(graph.get_graph().draw_mermaid())
        sys.exit()

    name = sys.argv[1] if len(sys.argv) > 1 else "타이레놀정500"
    question = sys.argv[2] if len(sys.argv) > 2 else "술 마시고 먹어도 돼?"
    cfg = load_settings()
    items = json.loads((Path(cfg["paths"]["data_dir"]) / "processed" / "drugs.json").read_text(encoding="utf-8"))
    item = next((it for it in items if name in it["itemName"]), None)
    if not item:
        sys.exit(f"'{name}'이(가) 들어간 약이 선정 목록에 없습니다.")

    state = {"item_id": item["itemSeq"], "item_name": item["itemName"],
             "ingredients": item["ingredients"], "question": question}
    for update in graph.stream(state, stream_mode="updates"):   # 노드가 끝날 때마다 출력
        node, out = next(iter(update.items()))
        if node == "retrieve":
            print(f"[retrieve] 수집 상태: {out['prep']['status']}, 근거 {len(out['evidence'])}건")
        else:
            print(f"[generate] 답변:\n{out['answer']}\n")
            print(format_citations(out["cited"]))
