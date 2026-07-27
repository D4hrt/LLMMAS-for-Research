"""オーケストレータ: 決定的な制御フロー(A1) + 共有状態 Blackboard(B2)。

制御の流れ(図と対応) — ボトムアップ:
    ②面談 → ①検索プラン(広めの種クエリをN本)
          → 論文を大きめに収集＆重複除去(プール)
          → [②クラスタリング ⇄ クラスタ品質チェック の自己批評ループ]
          → [各クラスタごとに 文献マップ生成⇄忠実性チェック の自己批評ループ] → 完了

※ 方向性を先に決める(トップダウン)と、まだ論文を見ていないLLMの想像が調査を歪めるため、
   方向性は「実際に集まった論文」から立ち上げる。方向性の"数"も指定せず、プールの実態に委ねる
   (少数=興味が絞れている/分野が狭い, 多数=分野が多様、という情報になる)。数ではなく質を
   自己批評ループ(過分割・混在・取りこぼしを潰す)で担保する。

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
    PaperCluster,
    DirectionClusters,
    Paper,
    DirectionResult,
    DirectionSignals,
)

# 進捗を CLI に伝えるためのコールバック(なければ黙る)
Reporter = Callable[[str], None]


def _noop(_: str) -> None:
    pass


def _paper_key(p: Paper) -> str:
    """重複除去のキー。IDがあればID、無ければタイトルで正規化。"""
    return p.arxiv_id.strip().lower() or p.title.strip().lower()


def _gather_pool(queries: list[str], report: Reporter) -> list[Paper]:
    """種クエリごとに検索し、重複を除いた論文プールを作る。"""
    pool: list[Paper] = []
    seen: set[str] = set()
    for i, q in enumerate(queries, 1):
        papers = retrieval.search(
            q,
            settings.papers_per_query,
            source=settings.source,
            s2_key=settings.semantic_scholar_api_key,
        )
        new = 0
        for p in papers:
            k = _paper_key(p)
            if k and k not in seen:
                seen.add(k)
                pool.append(p)
                new += 1
        report(f"  [種{i}/{len(queries)}] {q!r} → {len(papers)}件取得 (新規{new}件)")
    return pool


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


def _resolve_papers(cluster: PaperCluster, pool: list[Paper]) -> list[Paper]:
    """クラスタの paper_refs を、プール内の実 Paper に解決する。
    LLM が実在しない ref を返した場合は黙って捨てる(捏造を混ぜないため)。"""
    by_key: dict[str, Paper] = {}
    for p in pool:
        by_key[_paper_key(p)] = p
        by_key[p.title.strip().lower()] = p
    out: list[Paper] = []
    seen: set[str] = set()
    for ref in cluster.paper_refs:
        p = by_key.get(ref.strip().lower())
        if p and _paper_key(p) not in seen:
            seen.add(_paper_key(p))
            out.append(p)
    return out


def refine_clusters(
    profile: StudentProfile,
    pool: list[Paper],
    report: Reporter = _noop,
) -> tuple[DirectionClusters, int]:
    """クラスタリング⇄品質チェック の Reflexion ループ。数は検査せず、質(過分割・混在・
    取りこぼし)だけを門番として直す。合格するか上限で確定する。
    戻り値: (確定したクラスタ, 束ね直した回数=検査の発火回数)。"""
    reflections: list[str] = []

    clusters = agents.cluster_papers(profile, pool, reflections)
    check = agents.check_clusters(clusters, pool)

    while not check.ok and len(reflections) < settings.max_revisions:
        report(
            f"  ↳ クラスタ品質に問題 ({len(check.issues)}件: 過分割/混在/取りこぼし)。"
            f"束ね直し [{len(reflections) + 1}/{settings.max_revisions}]"
        )
        reflections.append(check.critique)
        clusters = agents.cluster_papers(profile, pool, reflections)
        check = agents.check_clusters(clusters, pool)

    return clusters, len(reflections)


def refine_direction(
    profile: StudentProfile,
    cluster: PaperCluster,
    papers: list[Paper],
    report: Reporter = _noop,
) -> DirectionResult:
    """1つのクラスタについて 文献マップ生成⇄忠実性チェック の Reflexion ループを回す。

    新規性の採点はしない。チェックは「地図が論文に忠実か・無関係論文が無いか」の門番で、
    問題があれば critique を返して作り直させ、忠実になったら(または上限で)確定する。
    """
    reflections: list[str] = []  # エピソード記憶(過去の批評)

    lit_map = agents.map_literature(profile, cluster, papers, reflections)
    check = agents.check_faithfulness(lit_map, papers)

    while not check.ok and len(reflections) < settings.max_revisions:
        report(
            f"    ↳ 忠実性に問題 ({len(check.issues)}件: 捏造/無関係/取りこぼし)。"
            f"修正して再生成 [{len(reflections) + 1}/{settings.max_revisions}]"
        )
        reflections.append(check.critique)                          # 反省文を記憶に追加
        lit_map = agents.map_literature(profile, cluster, papers, reflections)  # 記憶を渡して再生成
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

    # ① 検索プラン: 方向性は決めず、広めの種クエリだけ撒く
    report(f"① 検索プランエージェント: 種クエリを{settings.num_seed_queries}本生成中...")
    state.plan = agents.plan_searches(state.profile, settings.num_seed_queries)

    # 収集: 種クエリごとに検索し、重複除去してプールを作る
    report(f"論文を収集中 ({settings.source})...")
    state.pool = _gather_pool(state.plan.queries, report)
    report(f"→ プール {len(state.pool)}件(重複除去後)")
    if not state.pool:
        report("論文が集まらなかったため終了します。")
        return state

    # ② クラスタリング⇄品質チェック: 実論文から方向性を立ち上げる(数は指定しない)
    report("② クラスタリングエージェント: プールから方向性を立ち上げ中(数はプールに委ねる)...")
    clusters, state.cluster_revisions = refine_clusters(state.profile, state.pool, report)
    state.overview = clusters.overview
    report(f"→ {len(clusters.clusters)}個の方向性が立ち上がった(束ね直し{state.cluster_revisions}回)")

    # 各クラスタ: 文献マップ生成⇄忠実性チェック
    for i, cluster in enumerate(clusters.clusters, 1):
        papers = _resolve_papers(cluster, state.pool)
        if not papers:
            report(f"[{i}] 「{cluster.title}」: 有効な論文が解決できずスキップ")
            continue
        report(f"[{i}/{len(clusters.clusters)}] 「{cluster.title}」({len(papers)}件) マップ生成⇄チェック中...")
        state.results.append(refine_direction(state.profile, cluster, papers, report))

    report("完了。")
    return state
