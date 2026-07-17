"""rich を使った CLI 表示。"""
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich import box

from .schemas import ResearchState

console = Console()


def _bullets(items: list[str], indent: str = "  ") -> str:
    return "\n".join(f"{indent}・{s}" for s in items) if items else f"{indent}(なし)"


def _signals_text(sig) -> str:
    parts = [f"論文{sig.num_papers}件"]
    if sig.year_min and sig.year_max:
        parts.append(f"出版年 {sig.year_min}–{sig.year_max}")
    parts.append(
        f"被引用中央値 {sig.median_citations}" if sig.median_citations is not None
        else "被引用 (データなし)"
    )
    return " / ".join(parts)


def _digests(digests, papers, indent: str = "  ") -> str:
    """paper_digests を、対応論文のURL/被引用と突き合わせて表示。"""
    by_ref = {}
    for p in papers:
        by_ref[p.arxiv_id] = p
        by_ref[p.title] = p
    lines = []
    for d in digests:
        p = by_ref.get(d.ref)
        meta = ""
        if p:
            y = f" {p.year}" if p.year else ""
            c = f" / 被引用{p.citation_count}" if p.citation_count is not None else ""
            meta = f"[{p.arxiv_id}{y}{c}]"
        lines.append(f"{indent}・{d.summary} {meta}")
        if p and p.url:
            lines.append(f"{indent}  {p.url}")
    return "\n".join(lines) if lines else f"{indent}(なし)"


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
    if not state.overview:
        return
    console.print(
        Panel(
            state.overview,
            title=f"分野の俯瞰 (収集した実論文{len(state.pool)}件から生成)",
            border_style="blue",
        )
    )


def show_comparison(state: ResearchState) -> None:
    table = Table(title="研究の方向性の比較（関連論文マップ）", box=box.ROUNDED, show_lines=True)
    table.add_column("#", justify="right", style="bold")
    table.add_column("方向性", style="bold", max_width=30)
    table.add_column("論文数", justify="center")
    table.add_column("出版年", justify="center")
    table.add_column("被引用中央値", justify="center")
    table.add_column("忠実性", justify="center")

    for i, r in enumerate(state.results, 1):
        sig = r.signals
        years = f"{sig.year_min}–{sig.year_max}" if sig.year_min and sig.year_max else "-"
        cites = str(sig.median_citations) if sig.median_citations is not None else "-"
        ok = r.check.ok if r.check else False
        faith = "[green]OK[/green]" if ok else "[yellow]要確認[/yellow]"
        table.add_row(str(i), r.lit_map.title, str(sig.num_papers), years, cites, faith)
    console.print(table)


def show_detail(state: ResearchState) -> None:
    for i, r in enumerate(state.results, 1):
        m = r.lit_map
        border = "green" if (r.check and r.check.ok) else "yellow"
        body = (
            f"[bold]この方向で今活発なこと[/bold]\n{m.overview}\n\n"
            f"[bold]論文ダイジェスト (取得論文の忠実な要約)[/bold]\n{_digests(m.paper_digests, r.papers)}\n\n"
            f"[bold]共通して扱う課題[/bold]\n{_bullets(m.common_challenges)}\n\n"
            f"[bold]論文自身が挙げる未解決・今後の課題[/bold]\n{_bullets(m.open_questions)}\n\n"
            f"[dim]── 客観シグナル: {_signals_text(r.signals)} ──[/dim]"
        )
        if r.check and not r.check.ok and r.check.issues:
            body += f"\n[yellow]忠実性の残課題[/yellow]: {'; '.join(r.check.issues)}"
        if r.reflections:
            hist = "\n".join(f"  試行{j}: {ref}" for j, ref in enumerate(r.reflections, 1))
            body += f"\n\n[dim]■ 忠実性チェックの修正履歴(Reflexion)[/dim]\n{hist}"
        console.print(Panel(body, title=f"方向性{i}: {m.title}", border_style=border))


def show_closing(state: ResearchState) -> None:
    console.print(
        "[dim italic]※ これは新規性を判定したものではなく、方向性ごとの「関連論文マップ」です。"
        "各論文の要約・被引用数・出版年を手がかりに、実際の論文(URL)を読んで、"
        "自分の興味と重ねてテーマを絞り込んでください。[/dim italic]"
    )
