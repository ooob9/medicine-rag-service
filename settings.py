"""
설정 불러오기 (청크·Top-k를 코드가 아니라 설정으로)
- config.yaml : 청크 크기, Top-k, 모델 등 실행 설정
- .env        : API 키

사용 예)
    from settings import load_settings, get_secret
    cfg = load_settings()
    cfg["chunking"]["chunk_size"]

    # 검증할 때 값만 바꿔서 비교 (파일은 그대로)
    cfg = load_settings(overrides={"retrieval": {"top_k": 10}})
"""
import copy
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.yaml"

REQUIRED_SECRETS = ["DATA_GO_KR_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "WIKI_USER_AGENT"]


class ConfigError(Exception):
    """설정 값이 잘못됐을 때 — 화면에는 메시지만 보여준다"""


def load_settings(path=CONFIG_PATH, overrides=None) -> dict:
    load_dotenv(ROOT / ".env")

    if not Path(path).exists():
        raise ConfigError(f"설정 파일이 없습니다: {Path(path).name}")
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}

    if overrides:
        cfg = _deep_merge(cfg, overrides)

    _validate(cfg)

    # 경로는 프로젝트 루트 기준 절대경로로
    cfg["paths"] = {k: str(ROOT / v) for k, v in cfg["paths"].items()}
    return cfg


def get_secret(name: str) -> str:
    """키를 꺼낸다. 없으면 어떤 키가 없는지만 알려준다 (값은 절대 출력하지 않음)"""
    load_dotenv(ROOT / ".env")
    value = os.getenv(name, "").strip()
    if not value:
        raise ConfigError(f".env에 {name}가 설정되지 않았습니다.")
    return value


def missing_secrets() -> list[str]:
    """비어 있는 키 이름 목록 — 화면의 '키 누락' 안내에 사용"""
    load_dotenv(ROOT / ".env")
    return [k for k in REQUIRED_SECRETS if not os.getenv(k, "").strip()]


def _validate(cfg: dict):
    ch, rt = cfg["chunking"], cfg["retrieval"]

    if ch["chunk_size"] <= 0:
        raise ConfigError("chunk_size는 0보다 커야 합니다.")
    if not 0 <= ch["chunk_overlap"] < ch["chunk_size"]:
        raise ConfigError("chunk_overlap은 0 이상, chunk_size 미만이어야 합니다.")

    if rt["search_type"] not in ("similarity", "mmr"):
        raise ConfigError("search_type은 similarity 또는 mmr이어야 합니다.")
    if rt["top_k"] < 1:
        raise ConfigError("top_k는 1 이상이어야 합니다.")
    if rt["search_type"] == "mmr" and rt["mmr_fetch_k"] < rt["top_k"]:
        raise ConfigError("mmr_fetch_k는 top_k 이상이어야 합니다.")
    if not 0 <= rt["mmr_lambda"] <= 1:
        raise ConfigError("mmr_lambda는 0~1 사이여야 합니다.")


def _deep_merge(base: dict, extra: dict) -> dict:
    merged = copy.deepcopy(base)
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = v
    return merged


if __name__ == "__main__":
    cfg = load_settings()
    print("청크  :", cfg["chunking"])
    print("검색  :", cfg["retrieval"])
    print("모델  :", cfg["models"]["chat"], "/", cfg["models"]["embedding"])
    print("DB 위치:", cfg["paths"]["chroma_dir"])

    print("\n비교용 덮어쓰기:", load_settings(overrides={"retrieval": {"top_k": 10}})["retrieval"]["top_k"])

    try:
        load_settings(overrides={"chunking": {"chunk_overlap": 1200}})
    except ConfigError as e:
        print("잘못된 값 검사:", e)

    missing = missing_secrets()
    print("\n누락된 키:", missing if missing else "없음")
