"""
Vector DB 연결 (Chroma + OpenAI 호환 임베딩)
- 임베딩 모델, 저장 위치는 config.yaml
- API 키와 API 주소는 .env
"""
import chromadb
from langchain_chroma import Chroma
from langchain_openai import OpenAIEmbeddings

from settings import get_secret, load_settings

_client = None
_embeddings = None


def get_client(cfg=None):
    """Chroma 클라이언트 (프로세스에서 하나만)"""
    global _client
    if _client is None:
        cfg = cfg or load_settings()
        _client = chromadb.PersistentClient(path=cfg["paths"]["chroma_dir"])
    return _client


def get_embeddings(cfg=None):
    global _embeddings
    if _embeddings is None:
        cfg = cfg or load_settings()
        _embeddings = OpenAIEmbeddings(
            model=cfg["models"]["embedding"],
            api_key=get_secret("OPENAI_API_KEY"),
            base_url=get_secret("OPENAI_BASE_URL"),
        )
    return _embeddings


def get_store(collection_name, cfg=None) -> Chroma:
    """LangChain Chroma 객체. 컬렉션이 없으면 만든다"""
    cfg = cfg or load_settings()
    return Chroma(
        client=get_client(cfg),
        collection_name=collection_name,
        embedding_function=get_embeddings(cfg),
    )


def count(collection_name, cfg=None) -> int:
    """
    컬렉션의 청크 수. 컬렉션이 없으면 0
    임베딩(API 키) 없이도 동작해서, 키 누락 상태에서도 화면에 색인 건수를 보여줄 수 있다
    """
    client = get_client(cfg)
    names = {c if isinstance(c, str) else c.name for c in client.list_collections()}
    return client.get_collection(collection_name).count() if collection_name in names else 0


def delete_collection(collection_name, cfg=None) -> bool:
    client = get_client(cfg)
    names = {c if isinstance(c, str) else c.name for c in client.list_collections()}
    if collection_name in names:
        client.delete_collection(collection_name)
        return True
    return False
