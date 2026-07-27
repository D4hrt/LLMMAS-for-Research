"""要約の忠実性を測る ── これが「マルチエージェント(D)固有の価値」を捉える指標。

引用が実在しても、単一プロンプト(C)は「要約の中身」を捏造・誇張しうる。
D の忠実性チェックループはそれを防ぐ。そこで、各出力の論文要約を
その論文の「実際の abstract」と突き合わせ、judge(上位モデル)が
 faithful / partial / fabricated を判定する。実在確認できた論文だけを対象にする。
"""
from __future__ import annotations
import time
from typing import Literal
from pydantic import BaseModel, Field

from theme_advisor import retrieval
from theme_advisor.llm import complete
from .conditions import EvalOutput, EvalRef
from .citations import _ARXIV_ID, _similar
from .judge import MODEL_JUDGE


class FaithVerdict(BaseModel):
    label: Literal["faithful", "partial", "fabricated"] = Field(
        description="faithful=abstractに支持される / partial=一部不正確・誇張 / fabricated=abstractにない主張・別物"
    )
    reason: str


_FS = """あなたは要約の忠実性を判定する校閲者です。
「論文の実際の abstract」と「主張された要約」を比べ、要約が abstract に忠実かを判定してください。
- faithful: 要約の内容が abstract に支持されている(多少の言い換えは可)。
- partial: 一部は合っているが、abstract にない誇張・不正確・混同がある。
- fabricated: abstract に無い主張が中心、または別の論文の内容にすり替わっている。
abstract に書かれていることだけを根拠に判定すること。"""


def get_abstract(ref: EvalRef) -> str | None:
    """ref の論文の実際の abstract を取得(タイトル一致を確認)。取れなければ None。"""
    aid = ref.arxiv_id.strip()
    if _ARXIV_ID.match(aid):
        p = retrieval.fetch_arxiv_by_id(aid)
        time.sleep(0.2)
        if p and p.abstract and _similar(ref.title, p.title) >= 0.6:
            return p.abstract
    for h in retrieval.search_openalex(ref.title, max_results=3):
        if h.abstract and _similar(ref.title, h.title) >= 0.6:
            time.sleep(0.2)
            return h.abstract
    time.sleep(0.2)
    return None


def judge_faithfulness(summary: str, abstract: str) -> FaithVerdict:
    user = f"# 論文の実際の abstract\n{abstract}\n\n# 主張された要約\n{summary}"
    return complete(_FS, user, FaithVerdict, model=MODEL_JUDGE, temperature=0)


def faithfulness_rate(output: EvalOutput) -> dict:
    checkable = faithful = partial = fabricated = 0
    details = []
    for d in output.directions:
        for p in d.papers:
            if not p.summary.strip():
                continue
            abstract = get_abstract(p)
            if not abstract:
                continue  # 実在確認できない論文は忠実性を測れない(=対象外)
            v = judge_faithfulness(p.summary, abstract)
            checkable += 1
            faithful += int(v.label == "faithful")
            partial += int(v.label == "partial")
            fabricated += int(v.label == "fabricated")
            details.append({"title": p.title, "label": v.label})
    return {
        "checkable": checkable,
        "faithful": faithful,
        "partial": partial,
        "fabricated": fabricated,
        "rate": (faithful / checkable) if checkable else None,
        "details": details,
    }
