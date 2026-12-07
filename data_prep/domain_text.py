"""
도메인에 묶인 화면 문구
설계 문서: docs/06_기능화면.md

도메인을 바꿀 때 이 파일만 고치면 화면 문구가 바뀌도록, 의약품 전용 문구를 여기 모은다.
"""

APP_TITLE = "약 알려주는 RAG"
APP_ICON = "💊"
ITEM_LABEL = "의약품"

# ── 면책 안내 (위험 도메인) ──
DISCLAIMER = (
    "이 서비스는 공개된 의약품 정보를 요약할 뿐이며, 진단·처방을 대신하지 않습니다. "
    "복용 전 의사 또는 약사와 상담하세요."
)

# ── 전문가 상담이 꼭 필요한 질문 (답변 위에 추가 경고) ──
CAUTION_KEYWORDS = [
    "임신", "임부", "수유", "모유",
    "아기", "영아", "신생아",
    "두 배", "두배", "더 먹", "많이 먹", "과다", "과량",
    "처방약", "복용 중인 약", "먹고 있는 약",
]
CAUTION_MESSAGE = (
    "이 질문은 개인 상황에 따라 판단이 달라집니다. "
    "아래 내용은 참고만 하시고, 꼭 의사 또는 약사와 상담하세요."
)

# ── 예시 질문 (빈 채팅 화면에 표시) ──
EXAMPLE_QUESTIONS = [
    "이 약의 주성분은 뭐고 어떻게 작용해?",
    "술 마시고 먹어도 돼?",
    "어떤 사람은 먹으면 안 돼?",
]
EXPLORE_EXAMPLES = [
    "졸리지 않은 알레르기약",
    "물 없이 먹을 수 있는 해열제",
    "속쓰림에 먹는 약",
]


def needs_caution(question: str) -> bool:
    q = (question or "").replace(" ", "")
    return any(k.replace(" ", "") in q for k in CAUTION_KEYWORDS)


def with_disclaimer(answer: str) -> str:
    """모든 답변 끝에 면책 문구를 코드로 붙인다 (프롬프트에 맡기지 않음)"""
    return f"{answer.rstrip()}\n\n---\n⚠️ {DISCLAIMER}"


if __name__ == "__main__":
    for q in ["타이레놀 주성분 뭐야?", "임신 중인데 먹어도 돼?", "두배로 먹으면 빨리 나아?"]:
        print(f"{q:25s} → 추가 경고: {needs_caution(q)}")
    print()
    print(with_disclaimer("아세트아미노펜이 주성분입니다[근거 1]."))
