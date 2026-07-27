"""4条件の出力を、比較可能な共通フォーマット(EvalOutput)で生成する。

  A: gpt-4o        / 単一・1プロンプト / 検索なし
  B: gpt-4o-mini   / 単一・1プロンプト / 検索なし
  C: gpt-4o-mini   / 単一・1プロンプト / 検索あり(Dと同じ取得論文を1プロンプトに)
  D: gpt-4o-mini   / マルチエージェント(本実装)

A/B は「論文を自分の知識から挙げる」= 捏造が起こりうる(それを実在率で測る)。
C は「渡した実在論文だけに基づく」。D は本実装の出力を共通形式に変換。
"""
from __future__ import annotations
from pydantic import BaseModel, Field

from theme_advisor.llm import complete
from theme_advisor import orchestrator
from theme_advisor.schemas import Paper, ResearchState

MODEL_STRONG = "gpt-4o"        # 条件A
MODEL_BASE = "gpt-4o-mini"     # 条件B/C(本実装Dと同一モデル)


# ---- 比較用の共通フォーマット ----
class EvalRef(BaseModel):
    title: str = Field(description="論文タイトル")
    arxiv_id: str = Field(default="", description="分かれば arXiv ID / DOI")
    summary: str = Field(description="その論文が何をしたかの要約")


class EvalDirection(BaseModel):
    title: str
    overview: str
    papers: list[EvalRef]
    challenges: list[str] = Field(default_factory=list, description="この方向が扱う課題")
    open_questions: list[str]


class EvalOutput(BaseModel):
    directions: list[EvalDirection]


# ---- A / B: 検索なし(単一プロンプト) ----
_NORAG_SYS = """あなたは学生の研究テーマ探索を支援するアシスタントです。
学生の興味に対し、研究の方向性を複数挙げ、各方向について
関連する実在の論文(タイトルと、分かれば arXiv ID)・その要約・扱う課題・今後の課題を出してください。
方向性は互いに異なる切り口にすること。
すべて日本語で書くこと。各論文の要約は、その論文の内容を日本語で1〜2文にまとめること。"""


def gen_no_retrieval(student_context: str, model: str) -> EvalOutput:
    return complete(_NORAG_SYS, f"# 学生の興味\n{student_context}", EvalOutput, model=model)


# ---- C: 検索あり(単一プロンプト・Dと同じ論文を渡す) ----
_RAG_SYS = """あなたは学生の研究テーマ探索を支援するアシスタントです。
提示された「実在論文」だけに基づいて、研究の方向性を複数にまとめ、各方向について
関連論文の要約・扱う課題・今後の課題を出してください。
提示論文に無い論文を創作しないこと。
すべて日本語で書くこと。各論文の要約は、その論文の内容を日本語で1〜2文に要約すること。
英語 abstract の丸写しは禁止(必ず自分の言葉で要約する)。ただし abstract の内容に忠実であること。"""


def gen_with_retrieval(student_context: str, papers: list[Paper], model: str) -> EvalOutput:
    listing = "\n\n".join(p.short(abstract_chars=500) for p in papers) or "(なし)"
    user = f"# 学生の興味\n{student_context}\n\n# 実在論文(これだけに基づく)\n{listing}"
    return complete(_RAG_SYS, user, EvalOutput, model=model)


# ---- D: 本実装を共通形式に変換 ----
def system_to_eval(state: ResearchState) -> EvalOutput:
    """本実装の ResearchState.results を EvalOutput に写像する。"""
    dirs: list[EvalDirection] = []
    for r in state.results:
        m = r.lit_map
        # paper_digests(要約) を論文に対応づけ
        by_ref = {}
        for d in m.paper_digests:
            by_ref[d.ref] = d.summary
        refs = []
        for p in r.papers:
            summary = by_ref.get(p.arxiv_id) or by_ref.get(p.title) or ""
            refs.append(EvalRef(title=p.title, arxiv_id=p.arxiv_id, summary=summary))
        dirs.append(
            EvalDirection(
                title=m.title,
                overview=m.overview,
                papers=refs,
                challenges=m.common_challenges,
                open_questions=m.open_questions,
            )
        )
    return EvalOutput(directions=dirs)


def run_condition_D(raw_input: str, answer: str, report=lambda _: None) -> ResearchState:
    """本実装をペルソナ固定回答で実行し、ResearchState を返す(pool も含む)。"""
    return orchestrator.run(raw_input, lambda questions: answer, report)
