"""
의약품 RAG 지식 서비스 — Streamlit 화면
실행: python -m streamlit run app.py
설계: docs/06_기능화면.md
"""
import logging
from pathlib import Path

import streamlit as st

from settings import ConfigError, load_settings, missing_secrets
from data_prep.domain_text import (
    APP_ICON, APP_TITLE, DISCLAIMER, EXAMPLE_QUESTIONS, EXPLORE_EXAMPLES, ITEM_LABEL,
)
from services.catalog import list_items
from services.combo import check_combination
from services.explore import explore
from services.same_ingredient import find_same
from vectorstore import store
from vectorstore.doc_index import item_doc_titles
from vectorstore.schema import META_COLLECTION

# 오류 내용은 화면이 아니라 로그 파일에만
Path("logs").mkdir(exist_ok=True)
logging.basicConfig(filename="logs/app.log", level=logging.INFO, encoding="utf-8",
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

st.set_page_config(page_title=APP_TITLE, page_icon=APP_ICON, layout="wide")

STATUS_TEXT = {
    "collected": "새로 수집한 문서 {n}건: {titles}",
    "cached": "이미 수집된 문서를 사용했습니다.",
    "no_results": "관련 위키 문서를 찾지 못해 의약품 정보만으로 답합니다.",
    "wiki_error": "위키백과에 연결하지 못해 의약품 정보만으로 답합니다.",
}


# ── 상태 확인 ──
def check_ready():
    """→ (질문 가능 여부, 색인 건수)"""
    try:
        cfg = load_settings()
    except ConfigError as e:
        st.error(f"설정 오류: {e}")
        return False, 0
    n_meta = store.count(META_COLLECTION, cfg)
    ok = True
    missing = [k for k in missing_secrets() if k != "DATA_GO_KR_KEY"]   # 화면 실행에는 공공데이터 키 불필요
    if missing:
        st.error(f"`.env`에 다음 항목이 없습니다: {', '.join(missing)}")
        ok = False
    if n_meta == 0:
        st.error(f"{ITEM_LABEL} 색인이 없습니다. `python -m scripts.index_meta`를 먼저 실행하세요.")
        ok = False
    return ok, n_meta


@st.cache_data(show_spinner=False)
def cached_items():
    return list_items()


def render_citations(cited):
    """답변에 실제로 인용된 근거만"""
    if not cited:
        st.caption("답변에 인용된 근거가 없습니다.")
        return
    with st.expander(f"답변에 사용한 근거 {len(cited)}건"):
        for c in cited:
            st.markdown(f"**[근거 {c['n']}]** {c['title']} · {c['source_label']} · [원문]({c['url']})")


def render_message(msg):
    with st.chat_message(msg["role"]):
        if msg.get("status"):
            st.caption(f"✓ {msg['status']}")
        st.markdown(msg["content"])
        if msg["role"] == "assistant" and not msg.get("error"):
            render_citations(msg.get("cited", []))


def ask(item, question):
    """질문 처리: LangGraph를 노드 단위로 실행하며 진행 상태 표시"""
    from rag.graph import graph   # 무거운 import는 질문할 때

    history = st.session_state.history.setdefault(item["item_id"], [])
    history.append({"role": "user", "content": question})
    render_message(history[-1])

    state = {"item_id": item["item_id"], "item_name": item["item_name"],
             "ingredients": item["ingredients"], "question": question}
    result, status_line = {}, ""
    with st.chat_message("assistant"):
        with st.status("문서를 준비하고 근거를 찾는 중…", expanded=False) as status:
            try:
                for update in graph.stream(state, stream_mode="updates"):
                    node, out = next(iter(update.items()))
                    result.update(out)
                    if node == "retrieve":
                        prep = out["prep"]
                        status_line = STATUS_TEXT.get(prep["status"], "").format(
                            n=len(prep["new_titles"]), titles=", ".join(prep["new_titles"]))
                        st.write(f"✓ {status_line}")
                        st.write(f"✓ 근거 {len(out['evidence'])}건을 찾았습니다.")
                        status.update(label="답변을 작성하는 중…")
                status.update(label="완료", state="complete")
            except Exception:
                log.exception("질문 처리 실패")
                status.update(label="오류", state="error")
                result = {"answer": "일시적인 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.", "error": True}

    history.append({"role": "assistant", "content": result.get("answer", ""),
                    "cited": result.get("cited", []), "status": status_line,
                    "error": result.get("error", False)})
    st.rerun()   # 사이드바의 수집 문서 목록까지 갱신


def select_item(item_id):
    """카드의 버튼 → 그 약을 선택 (위젯 콜백이라 사이드바 선택 상자 값을 바꿀 수 있음)"""
    st.session_state.item_id = item_id


def item_card(it):
    with st.container(border=True):
        st.markdown(f"**{it['item_name']}**  \n{it['category']} · 겹치는 성분: {', '.join(it['common'])}")
        c1, c2 = st.columns([1, 1])
        c1.markdown(f"[식약처 원문]({it['url']})")
        c2.button("이 약에 질문하기", key=f"go_{it['item_id']}", on_click=select_item, args=(it["item_id"],))


# ── 화면 ──
if "history" not in st.session_state:
    st.session_state.history = {}       # 품목기준코드별 대화 기록

with st.sidebar:
    st.title(f"{APP_ICON} {APP_TITLE}")
    ready, n_meta = check_ready()
    st.caption(f"{ITEM_LABEL} 색인: {n_meta}건")   # 항상 표시

    items = cached_items() if n_meta else []
    by_id = {it["item_id"]: it for it in items}
    st.selectbox(
        f"질문할 {ITEM_LABEL}", options=list(by_id), key="item_id", index=None,
        placeholder="약 이름을 입력하세요",
        format_func=lambda i: f"{by_id[i]['item_name']} ({by_id[i]['entp_name']})",
    )
    item = by_id.get(st.session_state.get("item_id"))
    if item:
        st.divider()
        st.markdown(f"**분류**: {item['category']}")
        st.markdown(f"**주성분**: {', '.join(item['ingredients'])}")
        titles = item_doc_titles(item["item_id"])
        st.markdown(f"**수집된 문서 {len(titles)}건**")
        if titles:
            st.caption(" · ".join(titles))

st.warning(f"⚠️ {DISCLAIMER}")   # 면책 안내 항상 고정

tab_chat, tab_explore, tab_combo, tab_same = st.tabs(
    ["💬 질문하기", "🔍 조건으로 찾기", "💊 같이 먹어도 될까?", "🔁 같은 성분 제품"])

with tab_chat:
    if not item:
        st.info("왼쪽에서 질문할 약을 선택하세요.")
    else:
        st.subheader(item["item_name"])
        history = st.session_state.history.get(item["item_id"], [])
        for msg in history:
            render_message(msg)

        pending = None
        if not history:
            st.caption("이렇게 물어보세요")
            cols = st.columns(len(EXAMPLE_QUESTIONS))
            for col, q in zip(cols, EXAMPLE_QUESTIONS):
                if col.button(q, use_container_width=True, disabled=not ready):
                    pending = q

        typed = st.chat_input("이 약에 대해 물어보세요", disabled=not ready)
        question = typed or pending
        if question:
            ask(item, question)

# ── 💊 같이 먹어도 될까? ──
with tab_combo:
    st.caption("함께 먹으려는 약을 2~3개 고르면, 성분표를 비교해 겹치는 주성분을 확인합니다.")
    picked = st.multiselect(
        "함께 먹으려는 약", options=list(by_id), max_selections=3, key="combo_pick",
        default=[item["item_id"]] if item else [],
        format_func=lambda i: by_id[i]["item_name"],
    )
    if st.button("성분 겹침 확인", disabled=not ready or len(picked) < 2):
        with st.spinner("성분을 비교하고 근거를 찾는 중…"):
            try:
                st.session_state.combo = check_combination([by_id[i] for i in picked])
            except Exception:
                log.exception("성분 겹침 확인 실패")
                st.session_state.combo = {"error": True}

    res = st.session_state.get("combo")
    if res:
        if res.get("error"):
            st.error("일시적인 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.")
        else:
            if res["overlaps"]:
                for ing, names in res["overlaps"].items():
                    st.error(f"겹치는 주성분 **{ing}** — {', '.join(names)}")
            else:
                st.success("겹치는 주성분은 없습니다.")
            st.markdown(res["answer"])
            render_citations(res["cited"])

# ── 🔁 같은 성분 제품 ──
with tab_same:
    if not item:
        st.info("왼쪽에서 약을 선택하세요.")
    else:
        exact, partial = find_same(item, items)
        st.markdown(f"**{item['item_name']}**의 주성분: {', '.join(item['ingredients'])}")
        st.caption("근거: 각 제품의 의약품 정보(식약처) 성분표")
        st.markdown(f"#### 주성분이 완전히 같은 제품 ({len(exact)})")
        for it in exact:
            item_card(it)
        if not exact:
            st.caption("없음")
        st.markdown(f"#### 주성분이 일부 겹치는 제품 ({len(partial)})")
        for it in partial[:10]:
            item_card(it)
        if not partial:
            st.caption("없음")

# ── 🔍 조건으로 찾기 ──
with tab_explore:
    st.caption("원하는 약의 조건을 말로 입력하면, 조건에 맞는 약만 골라 보여줍니다. 예) " + " / ".join(EXPLORE_EXAMPLES))
    condition = st.text_input("조건", key="explore_q", placeholder=EXPLORE_EXAMPLES[0])
    if st.button("찾기", disabled=not ready or not condition.strip()):
        with st.spinner("후보를 찾고 조건에 맞는지 확인하는 중…"):
            try:
                st.session_state.explore = {"q": condition, **explore(condition)}
            except Exception:
                log.exception("조건 탐색 실패")
                st.session_state.explore = {"q": condition, "error": True}

    ex = st.session_state.get("explore")
    if ex:
        if ex.get("error"):
            st.error("일시적인 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.")
        elif not ex["results"]:
            st.info(f"'{ex['q']}' 조건에 맞는 약을 찾지 못했습니다.")
        else:
            st.markdown(f"후보 {ex['n_candidates']}개 중 **'{ex['q']}'** 조건에 맞는 약 {len(ex['results'])}개")
            for r in ex["results"]:
                with st.container(border=True):
                    st.markdown(f"**{r['item_name']}**  \n{r['category']} · 주성분: {', '.join(r['ingredients'])}")
                    st.caption(f"고른 이유: {r['reason']}")
                    c1, c2 = st.columns([1, 1])
                    c1.markdown(f"근거: [의약품 정보(식약처)]({r['url']})")
                    c2.button("이 약에 질문하기", key=f"ex_{r['item_id']}", on_click=select_item, args=(r["item_id"],))
