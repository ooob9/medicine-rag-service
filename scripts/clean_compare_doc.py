"""docs/rag_compare.md에서 직접 판정용 (기입) 칸 삭제
    python -m scripts.clean_compare_doc
"""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "docs" / "rag_compare.md"
s = p.read_text(encoding="utf-8")
s = "\n".join(l for l in s.split("\n") if not l.startswith(("| 사실 정확성", "| 모르는 것을")))
s = s.replace(" (기입) | (기입) |\n", "\n").replace(" | 사실 정확성 | 모른다고 답함 |", " |")
s = s.replace("|---|---|---|---|---|---|---|", "|---|---|---|---|---|")
lines = [l for l in s.split("\n") if "(기입)" not in l and "직접 판정" not in l]
s = "\n".join(lines).replace("비교 기준은 사실 정확성, 근거 제시 여부, 모르는 것을 모른다고 답하는지 세 가지다.",
                              "RAG 답변의 근거는 식약처 원문 링크로 바로 확인할 수 있다.")
p.write_text(s, encoding="utf-8")
print("정리 완료:", p.name)
