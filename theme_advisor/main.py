"""CLI エントリポイント。

  conda activate theme-advisor
  python -m theme_advisor.main                       # デフォルト(arXiv)
  python -m theme_advisor.main --source semanticscholar
"""
import argparse

from rich.prompt import Prompt

from . import orchestrator
from .config import settings
from .display import (
    console,
    show_profile,
    show_field_overview,
    show_comparison,
    show_detail,
    show_closing,
)


def _answer_questions(questions: list[str]) -> str:
    """面談の逆質問を1つずつ標準入力で聞き、Q&Aテキストにまとめて返す。"""
    console.print("\n[bold cyan]面談エージェントからの質問です。答えてください:[/bold cyan]")
    pairs = []
    for i, q in enumerate(questions, 1):
        ans = Prompt.ask(f"[cyan]Q{i}. {q}[/cyan]")
        pairs.append(f"Q{i}. {q}\nA{i}. {ans}")
    return "\n".join(pairs)


def _report(msg: str) -> None:
    console.print(f"[dim]{msg}[/dim]")


def main() -> None:
    parser = argparse.ArgumentParser(description="研究テーマ探索支援 マルチエージェントシステム")
    parser.add_argument(
        "--source",
        choices=["arxiv", "semanticscholar"],
        default=settings.source,
        help="論文検索に使うソース (default: arxiv)",
    )
    args = parser.parse_args()
    settings.source = args.source  # 以降 retrieval.search がこれを参照

    console.print("[bold]研究テーマ探索支援 マルチエージェントシステム[/bold] (Phase 1)")
    console.print(f"[dim]論文ソース: {settings.source}[/dim]\n")
    raw = Prompt.ask(
        "[bold]興味のある分野・関心のあることを自由に書いてください[/bold]\n"
    )

    console.print()
    state = orchestrator.run(raw, _answer_questions, _report)

    console.print()
    show_profile(state)
    console.print()
    show_field_overview(state)
    console.print()
    show_comparison(state)
    console.print()
    show_detail(state)
    console.print()
    show_closing(state)


if __name__ == "__main__":
    main()
