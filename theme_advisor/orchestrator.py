"""オーケストレータ: 決定的な制御フロー(A1) + 共有状態 Blackboard(B2)。

制御の流れ(図と対応):
    ②面談 → ①調査プラン(切り口N個+検索クエリ)
          → [各切り口ごとに 論文検索(RAG) → 文献マップ生成⇄忠実性チェック の自己批評ループ] → 完了

文献マップ⇄チェック は Reflexion に対応:
    Actor      = 文献マップ生成 (map_literature, 実論文に接地)
    Evaluator  = 忠実性チェック (check_faithfulness, 新規性ではなく捏造/無関係を検査)
    Reflection = チェックが返す critique を蓄積し(エピソード記憶)、再生成に渡す
"""
import statistics
from typing import Callable

from . import agents, retrieval
from .config import settings
from .schemas import (
    ResearchState,
    StudentProfile,
    Angle,
    Paper,
    DirectionResult,
    DirectionSignals,
)

# 進捗を CLI に伝えるためのコールバック(なければ黙る)
Reporter = Callable[[str], None]


def _noop(_: str) -> None:
    pass


def _compute_signals(papers: list[Paper]) -> DirectionSignals:
    """LLMではなくデータから客観シグナルを計算する(被引用数・出版年レンジ・論文数)。"""
    years = [p.year for p in papers if p.year]
    cites = [p.citation_count for p in papers if p.citation_count is not None]
    return DirectionSignals(
        num_papers=len(papers),
        year_min=min(years) if years else None,
        year_max=max(years) if years else None,
        median_citations=int(statistics.median(cites)) if cites else None,
    )


def refine_direction(
    profile: StudentProfile,
    angle: Angle,
    papers: list[Paper],
    report: Reporter = _noop,
) -> DirectionResult:
    """1つの切り口について 文献マップ生成⇄忠実性チェック の Reflexion ループを回す。

    新規性の採点はしない。チェックは「地図が論文に忠実か・無関係論文が無いか」の門番で、
    問題があれば critique を返して作り直させ、忠実になったら(または上限で)確定する。
    """
    reflections: list[str] = []  # エピソード記憶(過去の批評)

    lit_map = agents.map_literature(profile, angle, papers, reflections)
    check = agents.check_faithfulness(lit_map, papers)

    while not check.ok and len(reflections) < settings.max_revisions:
        report(
            f"    ↳ 忠実性に問題 ({len(check.issues)}件: 捏造/無関係/取りこぼし)。"
            f"修正して再生成 [{len(reflections) + 1}/{settings.max_revisions}]"
        )
        reflections.append(check.critique)                          # 反省文を記憶に追加
        lit_map = agents.map_literature(profile, angle, papers, reflections)  # 記憶を渡して再生成
        check = agents.check_faithfulness(lit_map, papers)

    return DirectionResult(
        lit_map=lit_map,
        check=check,
        signals=_compute_signals(papers),
        papers=papers,
        revision_count=len(reflections),
        reflections=reflections,
    )


def run(
    raw_input: str,
    answer_questions: Callable[[list[str]], str],
    report: Reporter = _noop,
) -> ResearchState:
    """パイプライン全体を実行して Blackboard を返す。

    answer_questions: 面談の逆質問リストを受け取り、回答テキストを返す関数
                      (CLIなら標準入力から集める。ここを差し替えればWeb化も可能)。
    """
    state = ResearchState(raw_input=raw_input)

    # ② 面談: 逆質問 → 回答 → 関心像の確定
    report("② 面談エージェント: 逆質問を生成中...")
    questions = agents.ask_clarifying_questions(raw_input).questions
    qa_text = answer_questions(questions)
    report("② 面談エージェント: 関心像を構造化中...")
    state.profile = agents.build_profile(raw_input, qa_text)

    # ① 調査プラン: 互いに直交する切り口を N個 + 検索クエリ
    report(f"① 調査プランエージェント: 切り口を{settings.num_directions}件立案中...")
    state.plan = agents.plan_survey(state.profile, settings.num_directions)

    # 各切り口: 論文検索(RAG) → 深掘り⇄評価 の自己批評ループ
    angles = state.plan.angles
    for i, angle in enumerate(angles, 1):
        report(f"[{i}/{len(angles)}] 「{angle.title}」 {settings.source}検索: {angle.query!r}")
        papers = retrieval.search(
            angle.query,
            settings.papers_per_direction,
            source=settings.source,
            s2_key=settings.semantic_scholar_api_key,
        )
        report(f"    → {len(papers)}件取得。文献マップ生成⇄忠実性チェック中...")
        result = refine_direction(state.profile, angle, papers, report)
        state.results.append(result)

    report("完了。")
    return state
