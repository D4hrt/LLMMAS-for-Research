"""
エージェント間でやり取りするデータ型の定義。
各エージェントの入出力＝ここで定義する Pydantic モデルであり、
それらを1つに束ねた ResearchState が Blackboard(共有状態) になる。

方針: 最終出力は「研究テーマの完成案」ではなく、
      学生がテーマを考えるための「素材」(方向性・背景・課題・今後の可能性・新規性の在り処)。
"""
from __future__ import annotations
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
    citation_count: int | None = None  # S2 / OpenAlex が返す被引用数(arXiv単体は None)

    def short(self, abstract_chars: int = 1200) -> str:
        """プロンプトに埋め込む用の表現。abstract はほぼ全文渡す(切り詰めすぎない)。"""
        y = f", {self.year}" if self.year else ""
        c = f", 被引用{self.citation_count}" if self.citation_count is not None else ""
        abst = self.abstract[:abstract_chars]
        return f"[{self.arxiv_id}{y}{c}] {self.title}\n  abstract: {abst}"


# ============================================================
# ① 検索プランエージェント（ボトムアップ: 方向性は決めず「広めの種クエリ」だけ出す）
#   ※ 方向性を先に決めると、まだ論文を見ていないLLMの想像が調査を歪めるため、
#     ここでは最終的な方向性を決めない。網羅のための検索の種だけを撒く。
# ============================================================
class SearchPlan(BaseModel):
    queries: list[str] = Field(
        description="論文を広く集めるための英語検索クエリ(種)。最終的な方向性ではない。"
    )


# ============================================================
# ② クラスタリングエージェント（集めた実論文から方向性を立ち上げる）
# ============================================================
class PaperCluster(BaseModel):
    title: str = Field(description="この論文群に共通する研究の方向性の名前(日本語)")
    rationale: str = Field(description="なぜこの論文群が1つの方向性としてまとまるか")
    paper_refs: list[str] = Field(description="この方向性に属する論文の参照ID(プール内のID)")


class DirectionClusters(BaseModel):
    overview: str = Field(description="集まった論文全体から見た、この分野の俯瞰(論文に基づくこと)")
    clusters: list[PaperCluster] = Field(description="論文から立ち上がった研究の方向性")


class ClusterCheck(BaseModel):
    """クラスタリングの質を検査する(Reflexion の Evaluator)。数ではなく質を見る。"""
    coherent: bool = Field(description="各クラスタが内部で1つの主題にまとまっているか")
    distinct: bool = Field(description="クラスタ同士が実質的に別の主題か(言い回し違いの過分割がないか)")
    issues: list[str] = Field(description="見つけた問題(同一主題の分割・主題が混在・取りこぼし等)を名指しで")
    critique: str = Field(description="問題があるとき、クラスタリングをやり直すための具体的な指示")

    @property
    def ok(self) -> bool:
        return self.coherent and self.distinct and not self.issues


# ============================================================
# 文献マップ生成エージェント（Reflexion の Actor）
#   方針転換: 新規性を「判定」せず、関連論文を忠実に地図化する。
#   1つの方向性について、取得論文の忠実な要約と、論文自身が語る課題を出す。
# ============================================================
class PaperDigest(BaseModel):
    ref: str = Field(description="対応する論文の arXiv ID もしくはタイトル")
    summary: str = Field(description="その論文が何をしたかの忠実な日本語要約(1〜2文)")


class LiteratureMap(BaseModel):
    title: str = Field(description="研究の方向性の名前")
    overview: str = Field(description="この方向で今どんな研究が活発かの俯瞰(提示論文に基づく)")
    paper_digests: list[PaperDigest] = Field(description="取得した各論文の忠実な要約")
    common_challenges: list[str] = Field(description="これらの論文が共通して扱っている課題")
    open_questions: list[str] = Field(
        description="論文自身が述べている未解決問題・今後の課題(abstractで言及される範囲。創作禁止)"
    )


# ============================================================
# 忠実性チェックエージェント（Reflexion の Evaluator を転用）
#   新規性を採点するのではなく、「地図が論文に忠実か」を検査する。
# ============================================================
class FaithfulnessCheck(BaseModel):
    faithful: bool = Field(description="要約・記述が提示論文の内容に忠実で、捏造がないか")
    relevance_ok: bool = Field(description="取り上げた論文が方向性に実際に関連しているか")
    issues: list[str] = Field(description="見つかった問題(捏造・無関係論文・根拠のない主張・取りこぼし)")
    critique: str = Field(description="問題があるとき、地図生成への具体的な修正指示(名指しで)")

    @property
    def ok(self) -> bool:
        return self.faithful and self.relevance_ok and not self.issues


# ============================================================
# 方向性ごとの客観シグナル（LLMではなくデータから計算する）
# ============================================================
class DirectionSignals(BaseModel):
    num_papers: int = 0
    year_min: int | None = None
    year_max: int | None = None
    median_citations: int | None = None  # S2/OpenAlex 由来。arXiv単体なら None


# ============================================================
# 1方向性の結果 と Blackboard
# ============================================================
class DirectionResult(BaseModel):
    """1つの方向性についての 文献マップ + 忠実性チェック + シグナル + 実論文 の束。"""
    lit_map: LiteratureMap
    check: FaithfulnessCheck | None = None
    signals: DirectionSignals = Field(default_factory=DirectionSignals)
    papers: list[Paper] = Field(default_factory=list, description="RAGで取得し地図の根拠にした実論文")
    revision_count: int = Field(default=0, description="忠実性チェックで作り直した回数")
    reflections: list[str] = Field(
        default_factory=list,
        description="Reflexionのエピソード記憶: 各試行でチェックが返した批評を蓄積し、再生成に渡す。",
    )


class ResearchState(BaseModel):
    """Blackboard: 全エージェントが読み書きする共有状態。"""
    raw_input: str = Field(description="学生からの最初の入力(自由記述)")
    profile: StudentProfile | None = None
    plan: SearchPlan | None = None                                  # 撒いた種クエリ
    pool: list[Paper] = Field(default_factory=list, description="集めた論文プール(重複除去済み)")
    overview: str = Field(default="", description="プールの実論文から生成した分野の俯瞰")
    cluster_revisions: int = Field(default=0, description="クラスタ品質チェックが発火して束ね直した回数")
    results: list[DirectionResult] = Field(default_factory=list)   # クラスタ(方向性)ごとの結果
