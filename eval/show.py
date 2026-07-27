"""評価結果(最新JSON)から、指定ペルソナ×条件の出力を読みやすく表示する。

  PYTHONPATH=. python -m eval.show marl            # 4条件すべて(ラベル付き)
  PYTHONPATH=. python -m eval.show marl C          # 条件Cだけ
  PYTHONPATH=. python -m eval.show marl C D --blind  # C と D を「出力1/出力2」で伏せて表示
                                                     # (ChatGPT等に貼ってブラインド評価させる用)
"""
from __future__ import annotations
import glob
import json
import sys


def _latest() -> str:
    files = sorted(glob.glob("eval/results/eval_2026*.json"))
    if not files:
        raise SystemExit("eval/results/ に結果JSONがありません")
    return files[-1]


def _fmt(out: dict) -> str:
    lines = []
    for i, d in enumerate(out["directions"], 1):
        lines.append(f"■ 方向性{i}: {d['title']}")
        lines.append(f"  概要: {d['overview']}")
        for p in d["papers"]:
            tag = f"[{p['arxiv_id']}] " if p.get("arxiv_id") else ""
            lines.append(f"  - {tag}{p['title']}")
            lines.append(f"      要約: {p['summary']}")
        if d.get("challenges"):
            lines.append(f"  課題: {'; '.join(d['challenges'])}")
        if d.get("open_questions"):
            lines.append(f"  今後の課題: {'; '.join(d['open_questions'])}")
    return "\n".join(lines)


def main() -> None:
    args = sys.argv[1:]
    blind = "--blind" in args
    args = [a for a in args if a != "--blind"]
    if not args:
        raise SystemExit("使い方: python -m eval.show <persona_id> [条件...] [--blind]")
    pid, conds = args[0], (args[1:] or ["A", "B", "C", "D"])

    path = _latest()
    data = json.load(open(path))
    try:
        r = next(x for x in data if x["persona"]["id"] == pid)
    except StopIteration:
        ids = ", ".join(x["persona"]["id"] for x in data)
        raise SystemExit(f"ペルソナ '{pid}' が見つかりません。利用可能: {ids}")

    print(f"# ファイル: {path}")
    print(f"# ペルソナ: {pid}")
    print(f"# 学生の興味: {r['persona']['raw']}")
    print(f"# （補足）: {r['persona']['answer']}")
    for i, c in enumerate(conds, 1):
        label = f"出力{i}" if blind else f"条件{c}"
        print(f"\n{'=' * 64}\n{label}\n{'=' * 64}")
        print(_fmt(r["outputs"][c]))
    if blind:
        mapping = ", ".join(f"出力{i}={c}" for i, c in enumerate(conds, 1))
        print(f"\n[伏せ字の対応(貼り付け時は消す): {mapping}]")


if __name__ == "__main__":
    main()
