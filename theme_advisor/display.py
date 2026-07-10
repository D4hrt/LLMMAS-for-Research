"""rich を使った CLI 表示。"""
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich import box

from .schemas import ResearchState, DirectionVerdict

console = Console()

_VERDICT_STYLE = {
    DirectionVerdict.solid: ("[green]充実[/green]", "green"),
    DirectionVerdict.needs_revision: ("[yellow]要深掘り[/yellow]", "yellow"),
    DirectionVerdict.weak: ("[red]乏しい[/red]", "red"),
}


def _bullets(items: list[str], indent: str = "  ") -> str:
    return "\n".join(f"{indent}・{s}" for s in items)


def _papers(papers, indent: str = "  ") -> str:
    if not papers:
        return f"{indent}(arXiv検索でヒットなし)"
    lines = []
    for p in papers:
        y = f" ({p.year})" if p.year else ""
        lines.append(f"{indent}・{p.title}{y}\n{indent}  {p.url}")
    return "\n".join(lines)


def show_profile(state: ResearchState) -> None:
    p = state.profile
    if p is None:
        return
    body = (
        f"[bold]分野[/bold]: {p.field}\n"
        f"[bold]興味[/bold]: {', '.join(p.interests)}\n"
        f"[bold]関心の焦点[/bold]: {p.focus}\n"
        f"[bold]知りたいこと[/bold]: {p.motivation}"
    )
    console.print(Panel(body, title="確定した関心像 (面談エージェント)", border_style="cyan"))


def show_field_overview(state: ResearchState) -> None:
    if state.plan is None:
        return
    console.print(
        Panel(state.plan.overview, title="分野の俯瞰 (調査プラン)", border_style="blue")
    )


def show_comparison(state: ResearchState) -> None:
    table = Table(title="研究の方向性の比較（テーマを考えるための素材）", box=box.ROUNDED, show_lines=True)
    table.add_column("#", justify="right", style="bold")
    table.add_column("方向性", style="bold", max_width=30)
    table.add_column("新規性", justify="center")
    table.add_column("妥当性", justify="center")
    table.add_column("総合", justify="center")
    table.add_column("評価", justify="center")
    table.add_column("深掘り", justify="center")

    for i, r in enumerate(state.results, 1):
        a = r.assessment
        verdict_label = _VERDICT_STYLE.get(a.verdict, (a.verdict, "white"))[0]
        table.add_row(
            str(i),
            r.direction.title,
            f"{a.novelty_score}/5",
            f"{a.soundness_score}/5",
            f"{a.overall_score}/5",
            verdict_label,
            f"{r.revision_count}回" if r.revision_count else "-",
        )
    console.print(table)


def show_detail(state: ResearchState) -> None:
    for i, r in enumerate(state.results, 1):
        d, a = r.direction, r.assessment
        _, border = _VERDICT_STYLE.get(a.verdict, ("", "white"))
        body = (
            f"[bold]この方向で研究されていること[/bold]\n{d.overview}\n\n"
            f"[bold]背景・なぜ重要か[/bold]\n{d.background}\n\n"
            f"[bold]何を課題にしているか[/bold]\n{_bullets(d.key_challenges)}\n\n"
            f"[bold]関連研究・最近の動向[/bold]\n{_bullets(d.related_work)}\n\n"
            f"[bold]今後の研究可能性[/bold]\n{_bullets(d.future_directions)}\n\n"
            f"[bold]新規性の切り込みどころ[/bold]\n{_bullets(d.novelty_opportunities)}\n\n"
            f"[bold]参考文献 (arXiv実データ)[/bold]\n{_papers(r.papers)}\n\n"
            f"[dim]── 評価: 新規性{a.novelty_score}/5 妥当性{a.soundness_score}/5 ──[/dim]\n"
            f"良い点: {'; '.join(a.strengths)}\n"
            f"懸念: {'; '.join(a.concerns)}"
        )
        if r.reflections:
            hist = "\n".join(f"  試行{j}: {ref}" for j, ref in enumerate(r.reflections, 1))
            body += f"\n\n[dim]■ 自己批評ループの履歴(Reflexion)[/dim]\n{hist}"
        console.print(Panel(body, title=f"方向性{i}: {d.title}", border_style=border))


def show_closing(state: ResearchState) -> None:
    console.print(
        "[dim italic]※ これらは決定版のテーマ案ではなく、テーマを考えるための素材です。"
        "「新規性の切り込みどころ」や「今後の研究可能性」を起点に、"
        "自分の興味と重ねてテーマを絞り込んでみてください。[/dim italic]"
    )
