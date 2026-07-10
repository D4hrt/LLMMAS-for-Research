"""オーケストレータ: 決定的な制御フロー(A1) + 共有状態 Blackboard(B2)。

制御の流れ(図と対応):
    ②面談 → ①調査プラン(切り口N個+検索クエリ)
          → [各切り口ごとに arXiv検索(RAG) → 深掘り分析⇄評価 の自己批評ループ] → 完了

深掘り⇄評価 は Reflexion に対応:
    Actor      = 深掘り分析 (analyze_direction, 実論文に接地)
    Evaluator  = 新規性・妥当性評価 (evaluate_direction)
    Reflection = 評価が返す critique を蓄積し(エピソード記憶)、分析の再試行に渡す
"""
from typing import Callable

from . import agents, retrieval
from .config import settings
from .schemas import (
    ResearchState,
    StudentProfile,
    Angle,
    Paper,
    DirectionVerdict,
    DirectionResult,
)

# 進捗を CLI に伝えるためのコールバック(なければ黙る)
Reporter = Callable[[str], None]


def _noop(_: str) -> None:
    pass


def refine_direction(
    profile: StudentProfile,
    angle: Angle,
    papers: list[Paper],
    report: Reporter = _noop,
) -> DirectionResult:
    """1つの切り口について 深掘り⇄評価 の Reflexion ループを回し、素材を確定する。

    C(ループ改良):
      - ベスト版を保持: 最も overall_score が高かった版を最終結果として残す
        (再分析で悪化した場合に上書きしない)。
      - 早期打ち切り: 再分析でスコアが改善しなければ、上限を待たずに止める
        (改善しないループを無駄に回さない)。
    """
    reflections: list[str] = []  # エピソード記憶(過去の批評)

    direction = agents.analyze_direction(profile, angle, papers, reflections)
    assessment = agents.evaluate_direction(profile, direction, papers)
    best_dir, best_assess = direction, assessment  # ベスト版

    while (
        assessment.verdict == DirectionVerdict.needs_revision
        and len(reflections) < settings.max_revisions
    ):
        report(
            f"    ↳ 深掘り不足 (新規{assessment.novelty_score}/妥当{assessment.soundness_score})。"
            f"批評を反映して再分析 [{len(reflections) + 1}/{settings.max_revisions}]"
        )
        reflections.append(assessment.critique)                       # 反省文を記憶に追加
        direction = agents.analyze_direction(profile, angle, papers, reflections)  # 記憶を渡して再試行
        assessment = agents.evaluate_direction(profile, direction, papers)

        if assessment.overall_score > best_assess.overall_score:
            best_dir, best_assess = direction, assessment  # 改善したので更新
        else:
            report("    ↳ 改善が見られないため早期打ち切り(ベスト版を採用)")
            break

    return DirectionResult(
        direction=best_dir,
        assessment=best_assess,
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
        report(f"    → {len(papers)}件取得。深掘り⇄評価中...")
        result = refine_direction(state.profile, angle, papers, report)
        state.results.append(result)

    report("完了。")
    return state
