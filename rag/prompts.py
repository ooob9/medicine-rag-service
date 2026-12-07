"""
프롬프트 3종과 출력 파싱
설계 문서: docs/04_프롬프트.md

- 프롬프트 1  검색어 추출   : 약 + 질문 → 위키 검색어 (JSON)
- 프롬프트 2  후보 문서 선별 : 검색 결과 후보 → 색인할 문서 번호 (JSON)
- 프롬프트 3  답변 생성      : 근거 목록 + 질문 → [근거 N]을 단 답변

LLM 출력을 그대로 믿지 않고, 반드시 지켜야 하는 규칙은 코드에서 한 번 더 보장한다.
"""
import json
import re

# ─────────────────────────────────────────────
# 프롬프트 1. 검색어 추출
# ─────────────────────────────────────────────
QUERY_SYSTEM = """너는 의약품 성분과 약리학에 밝은 약사야.
사용자가 고른 일반의약품과 질문을 보고, 한국어 위키백과에서 근거 문서를 찾을 검색어를 만든다.

규칙:
1. ingredients: 주성분마다 검색어를 하나씩 만든다.
   - 위키백과 문서 제목에 가까운 일반명으로 바꾼다.
     예) 클로르페니라민말레산염 → 클로르페니라민, 아스코르브산 → 비타민 C
   - 주성분은 하나도 빠뜨리지 않는다.
2. topics: 질문에 답하려면 필요한 개념을 최대 {max_topics}개 만든다.
   예) "술 먹고 먹어도 돼?" → "간독성", "약물 상호작용"
   - 제품명(상표명)은 넣지 않는다. 위키백과에 제품 문서는 거의 없다.
   - 주성분만으로 충분하면 빈 배열로 둔다.
3. 각 검색어는 1~4 단어의 한국어로 쓴다.

반드시 아래 JSON 하나만 출력한다. 설명, 마크다운 코드블록은 쓰지 않는다.
{{"ingredients": ["..."], "topics": ["..."]}}"""

QUERY_USER = """제품명: {item_name}
주성분: {ingredients}
질문: {question}"""


def build_query_messages(item_name, ingredients, question, max_topics=2):
    return [
        ("system", QUERY_SYSTEM.format(max_topics=max_topics)),
        ("user", QUERY_USER.format(
            item_name=item_name,
            ingredients=", ".join(ingredients) or "(정보 없음)",
            question=question,
        )),
    ]


def parse_queries(raw_text, ingredients, max_topics=2):
    """
    프롬프트 1 출력 → 검색어 리스트
    - 주성분 검색어는 항상 앞에 둔다 (항목 자체를 다룬 문서는 항상 검색 대상)
    - 파싱에 실패하거나 주성분이 빠지면 정규화된 주성분명으로 채운다
    """
    data = parse_json(raw_text)
    data = data if isinstance(data, dict) else {}

    llm_ingr = [q for q in _as_str_list(data.get("ingredients"))]
    topics = _as_str_list(data.get("topics"))[:max_topics]

    # LLM이 주성분 수보다 적게 냈으면 원래 성분명으로 보충
    ingr_queries = llm_ingr if len(llm_ingr) >= len(ingredients) else llm_ingr + list(ingredients)

    return list(dict.fromkeys(ingr_queries + topics))


# ─────────────────────────────────────────────
# 프롬프트 2. 후보 문서 선별
# ─────────────────────────────────────────────
SELECT_SYSTEM = """너는 의약품 정보 서비스의 자료 담당자야.
위키백과 검색 결과 후보 중에서, 사용자의 질문에 근거로 쓸 수 있는 문서만 고른다.

고르는 기준:
- 약의 주성분 자체를 다룬 문서는 반드시 고른다.
- 질문에 답하는 데 필요한 의학·약학 개념 문서를 고른다.
- 동음이의어 문서, 사람·지명·작품 문서, 관련 없는 화학 물질 문서는 버린다.
- 최대 {max_select}개까지만 고른다.

반드시 고른 후보 번호의 JSON 배열 하나만 출력한다. 고를 게 없으면 []를 출력한다.
예) [0, 2, 5]"""

SELECT_USER = """제품명: {item_name}
주성분: {ingredients}
질문: {question}

후보:
{candidates}"""


def build_select_messages(item_name, ingredients, question, candidates, max_select=5):
    """candidates: [{"title": ..., "snippet": ...}, ...]  — 제목과 요약만 보여준다 (본문 X)"""
    lines = [f"[{i}] {c['title']} — {_one_line(c.get('snippet', ''))[:150]}"
             for i, c in enumerate(candidates)]
    return [
        ("system", SELECT_SYSTEM.format(max_select=max_select)),
        ("user", SELECT_USER.format(
            item_name=item_name,
            ingredients=", ".join(ingredients) or "(정보 없음)",
            question=question,
            candidates="\n".join(lines),
        )),
    ]


def parse_selection(raw_text, candidates, ingredient_queries, max_select=5):
    """
    프롬프트 2 출력 → 선택된 후보 인덱스 리스트
    - 주성분 이름과 제목이 같은 문서는 LLM 선택과 관계없이 항상 포함 (최우선 규칙)
    - 범위를 벗어난 번호, 중복 번호는 버린다
    """
    data = parse_json(raw_text)
    picked = [i for i in (data if isinstance(data, list) else [])
              if isinstance(i, int) and 0 <= i < len(candidates)]

    forced = forced_indices(candidates, ingredient_queries)

    others = [i for i in dict.fromkeys(picked) if i not in forced]
    return forced + others[:max(0, max_select - len(forced))]


def forced_indices(candidates, ingredient_queries):
    """
    제목(또는 리다이렉트 원래 제목)이 주성분 검색어와 같은 후보 = 약 자체를 다룬 문서
    예) '아세트아미노펜'으로 찾았는데 문서 제목이 '파라세타몰'(리다이렉트)인 경우도 포함
    """
    names = {_norm_title(q) for q in ingredient_queries}
    return [i for i, c in enumerate(candidates)
            if _norm_title(c.get("title")) in names or _norm_title(c.get("redirect")) in names]


# ─────────────────────────────────────────────
# 프롬프트 3. 답변 생성
# ─────────────────────────────────────────────
ANSWER_SYSTEM = """너는 일반의약품 정보를 안내하는 도우미야.
아래 [근거] 목록에 있는 내용만 사용해서 답한다.

규칙:
1. 근거에 없는 내용은 추측하지 않는다. 답을 찾을 수 없으면 "제공된 문서에서 확인되지 않습니다."라고 답한다.
2. 주요 주장 문장 끝에는 사용한 근거 번호를 [근거 1]처럼 붙인다. 여러 개면 [근거 1][근거 3]처럼 쓴다.
3. 근거마다 붙은 출처 유형(의약품 정보, 허가 원문, 위키백과)을 보고, 복용법·주의사항은 식약처 자료(의약품 정보, 허가 원문)를 우선한다.
4. 용량을 바꾸는 판단, 임신·수유 중 복용, 다른 약과 함께 먹어도 되는지에 대한 최종 판단은 하지 않는다.
   근거에 적힌 내용까지만 전하고, 의사 또는 약사와 상담하라고 안내한다.
5. 한국어로, 핵심부터 간결하게 답한다. 면책 문구는 따로 붙이지 않는다."""

ANSWER_USER = """[근거]
{evidence}

[질문]
{question}"""


def format_evidence(evidences):
    """
    evidences: [{"source_label": ..., "title": ..., "content": ...}, ...]
    → '[근거 1] (의약품 정보(식약처)) 타이레놀정…\\n내용' 형태. 번호는 1부터.
    """
    blocks = []
    for n, ev in enumerate(evidences, start=1):
        blocks.append(f"[근거 {n}] ({ev['source_label']}) {ev['title']}\n{ev['content'].strip()}")
    return "\n\n".join(blocks)


def build_answer_messages(evidences, question):
    return [
        ("system", ANSWER_SYSTEM),
        ("user", ANSWER_USER.format(evidence=format_evidence(evidences), question=question)),
    ]


def extract_citations(answer, n_evidence):
    """답변 본문의 [근거 N] → 실제로 인용된 번호 (존재하는 번호만, 등장 순서대로) """
    nums = [int(n) for n in re.findall(r"\[근거\s*(\d+)\]", answer)]
    return [n for n in dict.fromkeys(nums) if 1 <= n <= n_evidence]


# ─────────────────────────────────────────────
# 공통 도우미
# ─────────────────────────────────────────────
def parse_json(raw_text):
    """LLM 출력에서 JSON 하나를 꺼낸다. 코드블록·앞뒤 설명이 붙어도 처리. 실패하면 None"""
    if not raw_text:
        return None
    text = re.sub(r"```(?:json)?", "", raw_text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    match = re.search(r"(\{.*\}|\[.*\])", text, re.S)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            return None
    return None


def _as_str_list(value):
    if not isinstance(value, list):
        return []
    return [v.strip() for v in value if isinstance(v, str) and v.strip()]


def _one_line(text):
    text = re.sub(r"<[^>]+>", "", text or "")   # 위키 검색 snippet의 <span> 태그 제거
    return re.sub(r"\s+", " ", text).strip()


def _norm_title(title):
    return re.sub(r"\s+", "", title or "").lower()


if __name__ == "__main__":
    ingr = ["아세트아미노펜", "클로르페니라민말레산염"]

    print("── 프롬프트 1 파싱 ──")
    ok = '```json\n{"ingredients": ["아세트아미노펜", "클로르페니라민"], "topics": ["간독성"]}\n```'
    print("정상     :", parse_queries(ok, ingr))
    print("주성분 누락:", parse_queries('{"ingredients": ["아세트아미노펜"], "topics": []}', ingr))
    print("파싱 실패 :", parse_queries("검색어는 아세트아미노펜입니다", ingr))

    print("\n── 프롬프트 2 파싱 ──")
    cands = [{"title": "아세트아미노펜"}, {"title": "간독성"},
             {"title": "타이레놀 (동음이의)"}, {"title": "클로르페니라민"}]
    print("LLM이 [1] 선택 :", parse_selection("[1]", cands, ["아세트아미노펜", "클로르페니라민"]))
    print("범위 밖 번호  :", parse_selection("[1, 9, 1]", cands, ["아세트아미노펜"]))

    print("\n── 프롬프트 3 ──")
    evs = [{"source_label": "의약품 정보(식약처)", "title": "타이레놀정500", "content": "효능: 해열, 진통"},
           {"source_label": "위키백과", "title": "아세트아미노펜", "content": "간에서 대사된다."}]
    print(build_answer_messages(evs, "술 마시고 먹어도 돼?")[1][1])
    ans = "간 손상 위험이 있습니다[근거 2]. 해열진통제입니다[근거 1][근거 2]. 없는 번호[근거 7]"
    print("\n인용된 근거:", extract_citations(ans, len(evs)))


# ─────────────────────────────────────────────
# 특화 기능: 같이 먹어도 될까?
# ─────────────────────────────────────────────
COMBO_SYSTEM = """너는 일반의약품의 성분 중복을 안내하는 도우미야.
[판정 결과]는 시스템이 각 약의 성분표를 비교해 확정한 사실이다. 바꾸거나 다시 판단하지 않고 그대로 전한다.

규칙:
1. [근거]에 있는 내용만 사용한다. 근거에 없으면 "제공된 문서에서 확인되지 않습니다."라고 쓴다.
2. 주요 주장 문장 끝에 [근거 1]처럼 근거 번호를 붙인다.
3. 겹치는 성분이 있으면, 그 성분을 함께 먹을 때 근거에 적힌 위험(과다 복용, 주의사항 등)을 설명한다.
4. 겹치는 성분이 없어도, 각 약의 상호작용·주의사항에 서로 관련된 내용이 있는지 근거로 확인한다.
5. "함께 먹어도 된다/안 된다"는 최종 판단은 하지 않고, 의사 또는 약사와 상담하라고 안내한다.
6. 한국어로 간결하게 답한다. 면책 문구는 붙이지 않는다."""

COMBO_USER = """[선택한 약]
{items}

[판정 결과]
{overlaps}

[근거]
{evidence}"""


def build_combo_messages(items, overlaps, evidences):
    item_lines = "\n".join(f"- {it['item_name']}: {', '.join(it['ingredients'])}" for it in items)
    if overlaps:
        ov = "\n".join(f"- 겹치는 주성분 {ing}: {', '.join(names)}" for ing, names in overlaps.items())
    else:
        ov = "겹치는 주성분 없음"
    return [
        ("system", COMBO_SYSTEM),
        ("user", COMBO_USER.format(items=item_lines, overlaps=ov, evidence=format_evidence(evidences))),
    ]


# ─────────────────────────────────────────────
# 조건 기반 항목 탐색
# ─────────────────────────────────────────────
EXPLORE_SYSTEM = """너는 일반의약품 정보에서 조건에 맞는 약을 고르는 약사야.
사용자의 조건과 후보 약들의 정보를 읽고, 조건을 **모두** 만족하는 약만 고른다.

규칙:
1. 후보 정보에 적힌 내용으로만 판단한다. 적혀 있지 않은 것은 추측하지 않는다.
2. "졸리지 않은", "~가 없는" 같은 부정 조건은, 후보 정보(주의사항, 부작용 등)에 그 내용이 적혀 있으면 고르지 않는다.
3. 조건과 관련된 내용이 정보에 없어서 판단할 수 없는 약도 고르지 않는다.
4. reason에는 후보 정보에서 확인한 내용을 한 문장으로 쓴다.
5. 최대 {max_results}개까지, 조건에 잘 맞는 순서로 고른다.

반드시 아래 형식의 JSON 배열 하나만 출력한다. 맞는 약이 없으면 []를 출력한다.
[{{"index": 0, "reason": "..."}}]"""

EXPLORE_USER = """[조건]
{condition}

[후보]
{candidates}"""


def build_explore_messages(condition, candidates, max_results=5, max_chars=700):
    """candidates: [{"text": 항목 텍스트}, ...] — 토큰 절약을 위해 후보마다 max_chars자까지만"""
    blocks = [f"[{i}]\n{c['text'][:max_chars]}" for i, c in enumerate(candidates)]
    return [
        ("system", EXPLORE_SYSTEM.format(max_results=max_results)),
        ("user", EXPLORE_USER.format(condition=condition, candidates="\n\n".join(blocks))),
    ]


def parse_explore(raw_text, n_candidates, max_results=5):
    """→ [{"index", "reason"}] (범위 밖·중복 번호 제거)"""
    data = parse_json(raw_text)
    out, seen = [], set()
    for row in data if isinstance(data, list) else []:
        if not isinstance(row, dict):
            continue
        i = row.get("index")
        if isinstance(i, int) and 0 <= i < n_candidates and i not in seen:
            seen.add(i)
            out.append({"index": i, "reason": str(row.get("reason", "")).strip()})
    return out[:max_results]
