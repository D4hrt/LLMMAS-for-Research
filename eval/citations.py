"""引用の実在率を客観的に測る。

各出力が挙げた論文タイトルを OpenAlex(キー不要・堅牢)で検索し、
上位ヒットのタイトルと十分に一致すれば「実在」とみなす。
※ judge(LLM)は論文の実在を判定できないため、ここは API 照合で行う。
"""
from __future__ import annotations
import re
import time

from theme_advisor import retrieval
from .conditions import EvalOutput, EvalRef

_ARXIV_ID = re.compile(r"^\d{4}\.\d{4,5}(v\d+)?$")  # 新形式 arXiv ID


def _norm_tokens(s: str) -> set[str]:
    s = s.lower()
    s = re.sub(r"[^a-z0-9぀-ヿ一-鿿 ]", " ", s)
    return {t for t in s.split() if len(t) > 1}


def _similar(a: str, b: str) -> float:
    """タイトルのトークン Jaccard 類似度。"""
    ta, tb = _norm_tokens(a), _norm_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def exists(ref: EvalRef, threshold: float = 0.6) -> bool:
    """実在確認。捏造(存在しないID/タイトル)や、IDは実在するがタイトルが食い違う
    こじつけを弾くため、次を行う:
      1) arXiv ID があれば arXiv で直接照合し、返ってきたタイトルが一致するか
      2) それ以外はタイトル検索(OpenAlex)で上位ヒットと一致するか
    """
    if not ref.title.strip():
        return False
    aid = ref.arxiv_id.strip()
    if _ARXIV_ID.match(aid):
        paper = retrieval.fetch_arxiv_by_id(aid)
        time.sleep(0.2)
        if paper and _similar(ref.title, paper.title) >= threshold:
            return True
        # ID照合が外れてもタイトルで救済(ID記載ミスの可能性)
    hits = retrieval.search_openalex(ref.title, max_results=3)
    time.sleep(0.2)  # API への礼儀(過負荷回避)
    return any(_similar(ref.title, h.title) >= threshold for h in hits)


def existence_rate(output: EvalOutput) -> dict:
    """出力全体の引用実在率を計算。個別判定も返す。"""
    refs = [p for d in output.directions for p in d.papers]
    results = []
    real = 0
    for r in refs:
        ok = exists(r)
        real += int(ok)
        results.append({"title": r.title, "arxiv_id": r.arxiv_id, "real": ok})
    total = len(refs)
    return {
        "total": total,
        "real": real,
        "rate": (real / total) if total else None,
        "details": results,
    }
