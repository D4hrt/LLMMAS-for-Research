"""評価を実行する。

  conda activate theme-advisor
  PYTHONPATH=. python -m eval.run_eval          # 全ペルソナ
  PYTHONPATH=. python -m eval.run_eval 1        # 先頭1件だけ(動作確認用)

各ペルソナで A/B/C/D を生成 → 引用実在率(API照合) → LLM-as-a-judge(D vs A/B/C) を回し、
サマリを表示して eval/results/ に JSON 保存する。
"""
from __future__ import annotations
import json
import sys
import pathlib
from datetime import datetime

from . import conditions as C
from . import citations, judge, faithfulness

# ============================================================
# テスト入力(ペルソナ)。← 確定したらここを編集する。
#   raw:    学生の最初の自由記述
#   answer: 面談の逆質問への固定回答(全条件が同じ情報を得るために使う)
# ============================================================
PERSONAS = [
    {
        "id": "marl",
        "raw": "マルチエージェント強化学習(MARL)に興味があります。特にエージェント同士の協調をどう組み込むか、その報酬設計に関心があります。",
        "answer": "エージェント間の協調を学習にどう組み込むか（報酬の共有・形成や通信の設計）に一番惹かれます。特に協調を促す報酬設計に関心があります。理論も好きですが、実際に協調が生まれる仕組みを作る応用寄りの方向が好きです。",
    },
    {
        "id": "llm-eval",
        "raw": "大規模言語モデルの評価に興味があります。ベンチマークだけでは測れない能力の測り方や、評価の自動化に関心があります。",
        "answer": "人手評価に代わる自動評価(LLM-as-a-judge等)の信頼性や、推論・幻覚の評価に興味があります。理論より、実際に使える評価手法を作る方向が好きです。",
    },
    {
        "id": "ml-climate",
        "raw": "機械学習を気候・環境問題に応用する研究に興味があります。",
        "answer": "気象予測や、エネルギー最適化、災害予測などにMLを使う方向に惹かれます。社会的インパクトのある応用が好きです。",
    },
    # broad-ai は前回 API レート制限で計測が壊れたため末尾に置く(限定実行から外せる)
    {
        "id": "broad-ai",
        "raw": "AIに興味がありますが、まだ具体的なテーマは決まっていません。強化学習も生成AIも面白そうだと思っています。",
        "answer": "広く興味があって絞れていません。強いて言えば、AIを何か実世界の役に立つ形で使う方向に惹かれます。理論も応用も両方気になります。",
    },
]

AXES = ["usefulness", "specificity", "coverage", "overall"]


def _context(p: dict) -> str:
    return f"{p['raw']}\n（補足）{p['answer']}"


def run_persona(p: dict) -> dict:
    ctx = _context(p)
    print(f"\n=== ペルソナ [{p['id']}] ===")

    print("  D(本実装)を実行中...")
    state = C.run_condition_D(p["raw"], p["answer"])
    outD = C.system_to_eval(state)
    pool = state.pool
    print(f"    → プール{len(pool)}件 / 方向性{len(outD.directions)}個")

    print("  C(検索あり単一)を生成中...")
    outC = C.gen_with_retrieval(ctx, pool, C.MODEL_BASE)
    print("  B(検索なし・mini)を生成中...")
    outB = C.gen_no_retrieval(ctx, C.MODEL_BASE)
    print("  A(検索なし・gpt-4o)を生成中...")
    outA = C.gen_no_retrieval(ctx, C.MODEL_STRONG)

    outputs = {"A": outA, "B": outB, "C": outC, "D": outD}

    print("  引用実在率を照合中(API)...")
    existence = {k: citations.existence_rate(v) for k, v in outputs.items()}
    for k in ["A", "B", "C", "D"]:
        e = existence[k]
        r = f"{e['rate']:.0%}" if e["rate"] is not None else "—"
        print(f"    {k}: 実在 {e['real']}/{e['total']} ({r})")

    print("  要約の忠実性を判定中(実在論文 vs 実abstract)...")
    faith = {k: faithfulness.faithfulness_rate(v) for k, v in outputs.items()}
    for k in ["A", "B", "C", "D"]:
        f = faith[k]
        r = f"{f['rate']:.0%}" if f["rate"] is not None else "—"
        print(f"    {k}: 忠実 {f['faithful']}/{f['checkable']} ({r})  "
              f"[一部{f['partial']} 捏造{f['fabricated']}]")

    # D 固有の「検査の発火・修正」計測（C/A/B にはこれらの段階が存在しない）
    dir_fires = sum(1 for r in state.results if r.revision_count > 0)
    dir_fixed = sum(1 for r in state.results if r.revision_count > 0 and r.check and r.check.ok)
    checks = {
        "num_directions": len(state.results),
        "cluster_revisions": state.cluster_revisions,           # クラスタ品質チェックの発火回数
        "faith_fire_dirs": dir_fires,                            # 忠実性チェックが発火した方向性数
        "faith_fixed_dirs": dir_fixed,                           # そのうち最終的に忠実になった数
        "faith_total_revisions": sum(r.revision_count for r in state.results),
    }
    print(f"  D 検査の発火: クラスタ品質={checks['cluster_revisions']}回 束ね直し / "
          f"忠実性={checks['faith_fire_dirs']}/{checks['num_directions']}方向で発火"
          f"(うち修正成功{checks['faith_fixed_dirs']})　※C/A/Bにこの段階は無い")

    print("  judge(D vs A/B/C)を実行中...")
    versus = {}
    for k in ["A", "B", "C"]:
        versus[k] = judge.compare(ctx, outD, outputs[k])
        agg = versus[k]["aggregate"]["overall"]
        print(f"    D vs {k} 総合: Dの勝ち{agg['target_win']} / 負け{agg['other_win']} / 分{agg['tie']} (2回中)")

    return {
        "persona": p,
        "existence": existence,
        "faithfulness": faith,
        "checks": checks,
        "versus": versus,
        "outputs": {k: v.model_dump() for k, v in outputs.items()},
    }


def summarize(results: list[dict]) -> None:
    n = len(results)
    print("\n" + "=" * 60)
    print(f"サマリ（ペルソナ{n}件）")
    print("-" * 60)
    print("■ 論文数（平均・地図としての素材の豊富さ）")
    for k in ["A", "B", "C", "D"]:
        counts = [
            sum(len(d["papers"]) for d in r["outputs"][k]["directions"]) for r in results
        ]
        print(f"    {k}: {sum(counts)/len(counts):.1f} 件")
    print("■ 引用の実在率（平均）← RAG接地の効果")
    for k in ["A", "B", "C", "D"]:
        rates = [r["existence"][k]["rate"] for r in results if r["existence"][k]["rate"] is not None]
        avg = f"{sum(rates)/len(rates):.0%}" if rates else "—"
        print(f"    {k}: {avg}")
    print("■ 要約の忠実性（平均）← マルチエージェント(忠実性ループ)固有の効果")
    for k in ["A", "B", "C", "D"]:
        rates = [r["faithfulness"][k]["rate"] for r in results if r["faithfulness"][k]["rate"] is not None]
        avg = f"{sum(rates)/len(rates):.0%}" if rates else "—"
        print(f"    {k}: {avg}")
    print("■ D の検査の発火・修正（C/A/B にこの段階は無い）← マルチエージェント固有の動作")
    cl = sum(r["checks"]["cluster_revisions"] for r in results)
    ff = sum(r["checks"]["faith_fire_dirs"] for r in results)
    fx = sum(r["checks"]["faith_fixed_dirs"] for r in results)
    nd = sum(r["checks"]["num_directions"] for r in results)
    print(f"    クラスタ品質チェック: 全{n}ペルソナで計 {cl} 回 束ね直し")
    print(f"    忠実性チェック: 全{nd}方向のうち {ff} 方向で発火（うち修正成功 {fx}）")
    print("■ judge: D の勝ち数（各条件・全ペルソナ合計 / 最大 {}）".format(2 * n))
    for k in ["A", "B", "C"]:
        line = f"    D vs {k}: "
        for ax in AXES:
            w = sum(r["versus"][k]["aggregate"][ax]["target_win"] for r in results)
            line += f"{ax[:4]}={w} "
        print(line)
    print("  ※ C vs D の差＝マルチエージェント化の寄与 / B vs D＝設計全体 / A vs D＝上位モデルとの差")


def main() -> None:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else len(PERSONAS)
    personas = PERSONAS[:limit]
    results = [run_persona(p) for p in personas]
    summarize(results)

    out_dir = pathlib.Path("eval/results")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"eval_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print(f"\n保存: {path}")


if __name__ == "__main__":
    main()
