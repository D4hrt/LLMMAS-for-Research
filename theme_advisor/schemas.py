"""
エージェント間でやり取りするデータ型の定義。
各エージェントの入出力＝ここで定義する Pydantic モデルであり、
それらを1つに束ねた ResearchState が Blackboard(共有状態) になる。

方針: 最終出力は「研究テーマの完成案」ではなく、
      学生がテーマを考えるための「素材」(方向性・背景・課題・今後の可能性・新規性の在り処)。
"""
from __future__ import annotations
from enum import Enum
from pydantic import BaseModel, Field


# ============================================================
# ② 面談エージェント（工夫②: 能動的ヒアリング）
#   ※スキル・制約は聞かない。分野・興味・関心の焦点に絞る。
# ============================================================
class ClarifyingQuestions(BaseModel):
    """興味・関心を具体化するための逆質問(2-3個)。"""
    questions: list[str] = Field(description="学生への逆質問。2〜3個。")


class StudentProfile(BaseModel):
    """面談を経て確定した学生の関心像。"""
    field: str = Field(description="専攻・分野")
    interests: list[str] = Field(description="興味・関心のあるトピック")
    focus: str = Field(default="", description="関心の焦点・もう少し具体的にやりたい方向")
    motivation: str = Field(default="", description="研究で知りたいこと・やりたいこと")


# ============================================================
# 論文(RAGで arXiv から取得する実データ)
# ============================================================
class Paper(BaseModel):
    title: str
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    url: str = ""
    arxiv_id: str = ""
    abstract: str = ""

    def short(self, abstract_chars: int = 1200) -> str:
        """プロンプトに埋め込む用の表現。abstract はほぼ全文渡す(①: 切り詰めすぎない)。"""
        y = f", {self.year}" if self.year else ""
        abst = self.abstract[:abstract_chars]
        return f"[{self.arxiv_id}{y}] {self.title}\n  abstract: {abst}"


# ============================================================
# ① 調査プランエージェント（breadth: 異なる切り口を N個立て、英語検索クエリを付ける）
#   ※ N個の切り口を「互いに直交」させることで方向性の多様性を担保する。
# ============================================================
class Angle(BaseModel):
    title: str = Field(description="研究の方向性の名前(日本語, 例: 〇〇という方向)")
    rationale: str = Field(description="なぜこの切り口が学生の興味に合うか")
    query: str = Field(description="arXiv検索用の英語キーワード列(この切り口の論文を引くため)")


class SurveyPlan(BaseModel):
    overview: str = Field(description="その分野で今どんな研究が行われているかの俯瞰")
    angles: list[Angle] = Field(description="互いに異なる切り口の研究の方向性")


# ============================================================
# 深掘り分析エージェント（Reflexion の Actor）
#   1つの方向性について「考える材料」を生成する。
# ============================================================
class ResearchDirection(BaseModel):
    title: str = Field(description="研究の方向性の名前")
    overview: str = Field(description="この方向性で何が研究されているか")
    background: str = Field(description="背景・なぜ重要か")
    key_challenges: list[str] = Field(description="この方向性が何を課題にしているか")
    related_work: list[str] = Field(description="関連研究・最近の動向(代表的な研究/手法)")
    future_directions: list[str] = Field(description="研究内で述べられている今後の研究可能性")
    novelty_opportunities: list[str] = Field(description="新規性をどこに見出せるか(切り込みどころ)")


# ============================================================
# 評価エージェント（Reflexion の Evaluator）
#   実現可能性ではなく「新規性の余地」と「研究としての妥当性/深さ」で評価。
# ============================================================
class DirectionVerdict(str, Enum):
    solid = "solid"                    # 素材として十分深く筋が通っている
    needs_revision = "needs_revision"  # 方向は良いが浅い/根拠が弱い → 深掘り直し
    weak = "weak"                      # 新規性・妥当性ともに乏しい


class DirectionAssessment(BaseModel):
    novelty_score: int = Field(ge=1, le=5, description="新規性の余地 1(乏)〜5(豊)")
    soundness_score: int = Field(ge=1, le=5, description="研究としての妥当性・深さ 1〜5")
    overall_score: int = Field(ge=1, le=5, description="総合 1〜5")
    verdict: DirectionVerdict = Field(description="判定")
    strengths: list[str] = Field(description="良い点(どこに新規性/面白さがあるか)")
    concerns: list[str] = Field(description="懸念(既存研究との差別化の弱さ・浅さなど)")
    critique: str = Field(
        description="深掘り分析への具体的な改善指摘。needs_revision のとき分析はこれを読んで深掘り直す。"
    )


# ============================================================
# 1方向性の結果 と Blackboard
# ============================================================
class DirectionResult(BaseModel):
    """1つの方向性についての 素材 + 評価 + 参照した実論文 の束。最終一覧の単位。"""
    direction: ResearchDirection
    assessment: DirectionAssessment | None = None
    papers: list[Paper] = Field(
        default_factory=list, description="RAGで取得し、分析の根拠にした実論文"
    )
    revision_count: int = Field(default=0, description="自己批評ループで深掘り直した回数")
    reflections: list[str] = Field(
        default_factory=list,
        description="Reflexionのエピソード記憶: 各試行で評価が返した批評を蓄積し、分析の再試行に渡す。",
    )


class ResearchState(BaseModel):
    """Blackboard: 全エージェントが読み書きする共有状態。"""
    raw_input: str = Field(description="学生からの最初の入力(自由記述)")
    profile: StudentProfile | None = None
    plan: SurveyPlan | None = None
    results: list[DirectionResult] = Field(default_factory=list)
