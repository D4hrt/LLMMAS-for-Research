"""LLM-as-a-judge。ペア比較・ブラインド・左右入れ替え・ルーブリックでバイアスを抑える。

判定は上位モデル(gpt-4o)。引用の実在は判定できないので、ここでは
有用性・具体性・構造の明瞭さ のみを評価する(実在率は citations.py が別途担当)。
"""
from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field

from theme_advisor.llm import complete
from .conditions import EvalOutput

MODEL_JUDGE = "gpt-5.4"   # 評価対象(gpt-4o/mini)より上位・別系統。temperature=0 で決定的


class AxisVerdict(BaseModel):
    winner: Literal["1", "2", "tie"] = Field(description="どちらの出力が優れているか")
    reason: str = Field(description="判断理由(具体的に)")


class JudgeVerdict(BaseModel):
    usefulness: AxisVerdict = Field(description="有用性: 学生のテーマ検討の助けになるか")
    specificity: AxisVerdict = Field(description="具体性・根拠: 方向性・課題・論文が具体的で根拠があるか")
    coverage: AxisVerdict = Field(description="網羅性: 分野の見取り図として方向性を網羅・多様に示せているか")
    overall: AxisVerdict = Field(description="総合的にどちらが良いか")


_JUDGE_SYS = """あなたは研究テーマ探索支援の出力を評価する、公平で厳格な審査員です。
2つの出力(出力1 / 出力2)を、学生の興味に照らして比較し、次の3軸＋総合で優劣をつけてください。
- usefulness(有用性): 学生がテーマを考える助けに実際になるか
- specificity(具体性・根拠): 方向性・課題・挙げた論文が具体的で、根拠に踏み込んでいるか
- coverage(網羅性): 分野の見取り図として、方向性を網羅的・多様に示せているか
  (重要な研究方向の取りこぼしがないか)

【重要・バイアス排除】
- 詳しさ自体は研究支援では価値がある。具体的で根拠のある情報が多いほど良い。
  ただし、中身の増えない繰り返し・水増し・一般論の羅列は加点しないこと(文字数ではなく情報量で見る)。
- どちらが人間/AI/どのシステムかを推測しないこと。純粋に中身だけを見る。
- 甲乙つけがたい軸は tie でよい。無理に差をつけない。
- 引用論文が実在するかは判定しなくてよい(別途機械照合する)。内容の質だけを見る。"""


def _fmt(o: EvalOutput) -> str:
    lines = []
    for i, d in enumerate(o.directions, 1):
        lines.append(f"■ 方向性{i}: {d.title}")
        lines.append(f"  概要: {d.overview}")
        for p in d.papers:
            tag = f"[{p.arxiv_id}] " if p.arxiv_id else ""
            lines.append(f"  - {tag}{p.title} :: {p.summary}")
        if d.challenges:
            lines.append(f"  課題: {'; '.join(d.challenges)}")
        if d.open_questions:
            lines.append(f"  今後の課題: {'; '.join(d.open_questions)}")
    return "\n".join(lines) or "(空)"


def judge_pair(student_context: str, out1: EvalOutput, out2: EvalOutput) -> JudgeVerdict:
    user = (
        f"# 学生の興味\n{student_context}\n\n"
        f"# 出力1\n{_fmt(out1)}\n\n# 出力2\n{_fmt(out2)}"
    )
    return complete(_JUDGE_SYS, user, JudgeVerdict, model=MODEL_JUDGE, temperature=0)


_AXES = ["usefulness", "specificity", "coverage", "overall"]


def compare(student_context: str, target: EvalOutput, other: EvalOutput) -> dict:
    """target vs other を、左右入れ替えて2回判定し、target視点で集計する。
    各軸で target の {win, loss, tie}(0〜2) を返す。"""
    v1 = judge_pair(student_context, target, other)   # target=1, other=2
    v2 = judge_pair(student_context, other, target)   # other=1, target=2
    agg = {}
    for ax in _AXES:
        w = getattr(v1, ax).winner  # "1"=target
        w2 = getattr(v2, ax).winner  # "2"=target
        target_pts = int(w == "1") + int(w2 == "2")
        other_pts = int(w == "2") + int(w2 == "1")
        ties = int(w == "tie") + int(w2 == "tie")
        agg[ax] = {"target_win": target_pts, "other_win": other_pts, "tie": ties}
    return {"aggregate": agg, "reasons": {"order1": v1.model_dump(), "order2": v2.model_dump()}}
