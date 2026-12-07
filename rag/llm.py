"""
채팅 모델 연결 (SSAFY GMS, OpenAI 호환)
용도별 temperature는 config.yaml의 models.temperature
"""
from langchain_openai import ChatOpenAI

from settings import get_secret, load_settings

_cache = {}


def get_chat(purpose: str, cfg=None) -> ChatOpenAI:
    """
    purpose: "query" | "select" | "answer" (config.yaml의 temperature 키)
    같은 용도는 한 번 만든 객체를 재사용한다
    """
    if purpose not in _cache:
        cfg = cfg or load_settings()
        _cache[purpose] = ChatOpenAI(
            model=cfg["models"]["chat"],
            temperature=cfg["models"]["temperature"].get(purpose, 0),
            api_key=get_secret("OPENAI_API_KEY"),
            base_url=get_secret("OPENAI_BASE_URL"),
            timeout=60,
            max_retries=2,
        )
    return _cache[purpose]
