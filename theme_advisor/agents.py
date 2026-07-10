"""各エージェント = 専用システムプロンプト + 専用出力スキーマ を持つ1関数。

方針: 完成したテーマ案を出すのではなく、学生がテーマを考えるための
      「素材」(方向性・背景・課題・今後の可能性・新規性の在り処) を出す。
      評価は実現可能性ではなく「新規性の余地」「研究としての妥当性/深さ」で行う。
"""
from .llm import complete
from .schemas import (
    ClarifyingQuestions,
    StudentProfile,
    SurveyPlan,
    Angle,
    Paper,
    ResearchDirection,
    DirectionAssessment,
)


# ============================================================
# ② 面談エージェント（工夫②: 能動的ヒアリング / active elicitation）
# ============================================================
_INTERVIEWER_SYS = """あなたは学生の研究テーマ探索を支援する面談担当エージェントです。
学生の最初の記述は往々にして興味が漠然としています。
どの研究の方向性を深掘りすべきかを絞り込むために、興味・関心を具体化する
鋭い逆質問を2〜3個だけ作ってください。
(スキルや使える期間などの制約は聞かないこと。あくまで「何に興味があるか/何を面白いと思うか」を掘る。)"""


def ask_clarifying_questions(raw_input: str) -> ClarifyingQuestions:
    return complete(_INTERVIEWER_SYS, f"学生の最初の記述:\n{raw_input}", ClarifyingQuestions)


_PROFILE_SYS = """あなたは面談担当エージェントです。
学生の最初の記述と逆質問への回答をもとに、学生の関心像(StudentProfile)を構造化してください。
分野・興味・関心の焦点・研究で知りたいこと、を読み取れる範囲でまとめること。
スキルや制約は扱いません。"""


def build_profile(raw_input: str, qa_text: str) -> StudentProfile:
    user = f"# 学生の最初の記述\n{raw_input}\n\n# 逆質問と回答\n{qa_text}"
    return complete(_PROFILE_SYS, user, StudentProfile)


# ============================================================
# ① 調査プランエージェント（異なる切り口を N個 + arXiv検索クエリを立てる）
# ============================================================
_SURVEY_SYS = """あなたは調査プランを立てるエージェントです。
学生の関心像をもとに、その分野で「今どんな研究が行われているか」を俯瞰し、
学生が深掘りする価値のある研究の方向性(切り口)を {n} 個立ててください。

重要:
- {n} 個の切り口は必ず「互いに直交」させること。同じ話題の言い換えは禁止。
  例として、理論寄り/応用寄り/評価・ベンチマーク/学際・異分野融合 のように軸をずらす。
- 各切り口には、その方向の論文を arXiv で引くための英語キーワード列(query)を付けること。
  query は検索に効く具体的な専門用語を3〜6語で(日本語の直訳ではなく英語の技術用語)。"""


def plan_survey(profile: StudentProfile, n: int) -> SurveyPlan:
    return complete(
        _SURVEY_SYS.format(n=n), f"学生の関心像:\n{profile.model_dump_json(indent=2)}", SurveyPlan
    )


# ============================================================
# 深掘り分析エージェント（Reflexion の Actor）
# ============================================================
_ANALYST_SYS = """あなたは研究の方向性を深掘りする分析エージェントです。
与えられた方向性と、arXivから取得した実在論文をもとに、
学生がテーマを考えるための「素材」を作ってください。
完成したテーマ案や具体的な実験手順は出さないこと。あくまで考える材料を提供する。

含めるべき内容:
- overview: この方向性で何が研究されているか
- background: 背景・なぜ重要か
- key_challenges: 何を課題にしているか
- related_work: 関連研究・最近の動向
- future_directions: 論文で示唆される今後の研究可能性
- novelty_opportunities: この分野で新規性をどこに見出せるか(切り込みどころ)

【最重要・厳守】related_work は、提示された実在論文だけに基づいて書くこと。
論文名・著者・年号を創作してはならない。提示論文が不十分なら related_work は
その範囲で控えめに書くこと(存在しない引用を絶対に作らない)。
各 related_work 項目は「その論文の要点を日本語で1〜2文に要約し、末尾に (arXiv ID) を付す」形式で書くこと。
英語 abstract の丸写しは禁止(必ず自分の言葉で要約する)。
future_directions と novelty_opportunities は、提示論文のabstractで語られる
限界や今後の課題を根拠に、そこからの差分として述べること。

【改善】過去の試行で評価から指摘(reflection)が渡された場合は、その指摘を必ず反映し、
前回より深く・新規性の在り処が明確になるように分析し直してください。"""


def _papers_block(papers: list[Paper]) -> str:
    if not papers:
        return "# 取得できた実在論文\n(検索でヒットなし。related_workは創作せず控えめに書くこと)"
    body = "\n\n".join(p.short() for p in papers)
    return f"# 取得できた実在論文(related_workはこれらのみに基づくこと)\n{body}"


def analyze_direction(
    profile: StudentProfile,
    angle: Angle,
    papers: list[Paper],
    reflections: list[str],
) -> ResearchDirection:
    """papers = arXivから取得した実論文(接地の根拠)。
    reflections = 過去の試行で評価が返した批評の蓄積(Reflexionのエピソード記憶)。"""
    parts = [
        f"# 学生の関心像\n{profile.model_dump_json(indent=2)}",
        f"# 深掘りする方向性\n{angle.model_dump_json(indent=2)}",
        _papers_block(papers),
    ]
    if reflections:
        memory = "\n".join(f"- 試行{i + 1}への指摘: {r}" for i, r in enumerate(reflections))
        parts.append("# これまでの評価からの指摘(必ず反映して深掘り直すこと)\n" + memory)
    return complete(_ANALYST_SYS, "\n\n".join(parts), ResearchDirection)


# ============================================================
# 評価エージェント（Reflexion の Evaluator）
# ============================================================
_EVALUATOR_SYS = """あなたは研究の方向性を評価する査読者です。
提示された「方向性の分析(素材)」を、下の abstract 付き実在論文と照らして採点してください。

# novelty_score: 新規性の余地(既存研究と差別化できる切り込みが明確で独自か)
  5 = 既存研究と明確に差別化された独自の切り込みが複数あり、具体的
  4 = 明確な切り込みが1つはある
  3 = ありそうだが一般的("LLMと融合"など誰でも言えるレベル)
  2 = ほぼ既存研究の焼き直し
  1 = 新規性が見当たらない

# soundness_score: 研究としての妥当性・深さ(背景/課題/関連研究の整理が的確で、提示論文に接地しているか)
  5 = 提示論文の中身を的確に踏まえ、課題・関連研究が具体的で深い
  4 = 提示論文を引用し内容にほぼ即して整理できている(多少の粗さは許容)
  3 = 論文への言及はあるが表面的、または一部が一般論
  2 = 論文にほぼ接地せず一般論に終始
  1 = 整理が不正確/破綻、または存在しない論文への言及がある

# 採点の鉄則(重要)
- soundness は「下の実在論文に接地しているか」で決める。related_work が具体的な論文
  (arXiv ID やタイトル)を挙げ、その abstract の内容に沿って書けているなら soundness は最低でも 4。
- 「一般論だ」「具体性がない」という抽象的な批判は、それ自体が禁止。批判するなら
  『どの記述が、どの論文(ID)の abstract のどの内容と食い違う/取りこぼしているか』を必ず名指しで書くこと。
  名指しできないなら、その批判は成立していないので減点しないこと。
- 分析の質が方向性ごとに違えば、スコアも必ず差をつけること(全部同じ点は不可)。
- strengths と concerns は必ず両方埋めること。

# 判定(verdict)
- solid: novelty >= 4 かつ soundness >= 3。素材として十分使える(完璧である必要はない)。
- weak: novelty <= 2 または soundness <= 2。新規性か接地が根本的に乏しい。
- needs_revision: 上記以外で、名指しできる具体的な改善点が実在する場合のみ。

needs_revision の場合、critique には上の鉄則どおり、どの論文(ID)のどの内容を
どう反映すれば良くなるかを、名指しで具体的に書くこと(抽象的な指示は禁止)。"""


def evaluate_direction(
    profile: StudentProfile,
    direction: ResearchDirection,
    papers: list[Paper],
) -> DirectionAssessment:
    # ①: 評価役にも abstract を渡す(タイトルだけでは接地を検証できないため)
    refs = "\n\n".join(p.short() for p in papers) or "(なし)"
    user = (
        f"# 学生の関心像\n{profile.model_dump_json(indent=2)}\n\n"
        f"# 分析の根拠にすべき実在論文(abstract付き)\n{refs}\n\n"
        f"# 評価対象: 方向性の分析(素材)\n{direction.model_dump_json(indent=2)}"
    )
    return complete(_EVALUATOR_SYS, user, DirectionAssessment)
