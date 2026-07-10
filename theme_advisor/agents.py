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
    LiteratureMap,
    FaithfulnessCheck,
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
# 文献マップ生成エージェント（Reflexion の Actor）
#   新規性を「判定」せず、取得論文を忠実に地図化する。
# ============================================================
_MAPPER_SYS = """あなたは研究分野の文献を地図化するエージェントです。
与えられた方向性と、取得した実在論文(abstract付き)をもとに、
学生がテーマを考える出発点となる「文献マップ」を作ってください。

【最重要・これは支援方針そのもの】
- あなたの仕事は「新規性を判定する」ことではない。要約からの新規性判断は不可能なので試みないこと。
- あなたの仕事は「提示された実在論文が何を言っているかを、忠実に・正確に伝える」こと。

出力する内容:
- overview: これらの論文から見て、この方向で今どんな研究が活発かの俯瞰
- paper_digests: 各論文について ref(arXiv ID か タイトル) と summary(その論文が何をしたかの
  忠実な日本語要約1〜2文)。提示された論文だけを対象にし、存在しない論文を足さない。
- common_challenges: これらの論文が共通して扱っている課題
- open_questions: 論文自身が abstract で述べている未解決問題・今後の課題。
  論文が明示していないことを推測で「未解決」と書かない(創作禁止)。abstractに無ければ控えめに。

【厳守】すべて提示論文の abstract に忠実であること。論文名・著者・年号・数値・主張を創作しない。
英語 abstract の丸写しはせず、日本語で正確に要約する。

【改善】過去の試行でチェックから指摘(reflection)が渡された場合は、その指摘を必ず反映し、
より忠実で正確な地図に作り直すこと。"""


def _papers_block(papers: list[Paper]) -> str:
    if not papers:
        return "# 取得できた実在論文\n(検索でヒットなし。論文は創作せず、その旨を控えめに書くこと)"
    body = "\n\n".join(p.short() for p in papers)
    return f"# 取得できた実在論文(地図はこれらのみに基づくこと)\n{body}"


def map_literature(
    profile: StudentProfile,
    angle: Angle,
    papers: list[Paper],
    reflections: list[str],
) -> LiteratureMap:
    """papers = 取得した実論文(接地の根拠)。
    reflections = 過去の試行で忠実性チェックが返した批評(Reflexionのエピソード記憶)。"""
    parts = [
        f"# 学生の関心像\n{profile.model_dump_json(indent=2)}",
        f"# 対象の方向性\n{angle.model_dump_json(indent=2)}",
        _papers_block(papers),
    ]
    if reflections:
        memory = "\n".join(f"- 試行{i + 1}への指摘: {r}" for i, r in enumerate(reflections))
        parts.append("# これまでのチェックからの指摘(必ず反映して作り直すこと)\n" + memory)
    return complete(_MAPPER_SYS, "\n\n".join(parts), LiteratureMap)


# ============================================================
# 忠実性チェックエージェント（Reflexion の Evaluator を転用）
#   新規性を採点せず、「地図が論文に忠実か」だけを検査する。
# ============================================================
_CHECKER_SYS = """あなたは文献マップの忠実性を検査する校閲者です。
新規性や研究の善し悪しは評価しません。検査するのは次の2点だけです。

1. faithful: 地図の各記述(overview / paper_digests / common_challenges / open_questions)が、
   下の実在論文の abstract に忠実か。捏造(存在しない論文・書かれていない主張・誤った数値や
   結論)が無いか。paper_digests の要約が対応論文の abstract と食い違っていないか。
2. relevance_ok: 取り上げた論文が、この方向性に実際に関連しているか(無関係な論文を
   地図に混ぜていないか)。

issues には、見つけた問題を『どの記述が、どの論文(ID)の abstract のどの内容と食い違う/
無関係か』の形で名指しで列挙すること(抽象的な指摘は不可)。問題が無ければ issues は空に。
critique には、issues を修正するための具体的な指示を書くこと(問題が無ければ空でよい)。
忠実で関連も妥当なら faithful=true, relevance_ok=true, issues=[] とすること。
(要約が多少あっさりでも、忠実で無関係論文が無ければ合格。深さは問わない。)"""


def check_faithfulness(
    lit_map: LiteratureMap,
    papers: list[Paper],
) -> FaithfulnessCheck:
    refs = "\n\n".join(p.short() for p in papers) or "(なし)"
    user = (
        f"# 根拠にすべき実在論文(abstract付き)\n{refs}\n\n"
        f"# 検査対象: 生成された文献マップ\n{lit_map.model_dump_json(indent=2)}"
    )
    return complete(_CHECKER_SYS, user, FaithfulnessCheck)
