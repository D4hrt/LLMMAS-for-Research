# 研究テーマ探索支援 マルチエージェントシステム

学生の興味をもとに、複数の LLM エージェントが協調して
**「研究テーマを考えるための素材」** を生成・比較する CLI システム。

完成したテーマ案を渡すのではなく、**方向性・背景・課題・今後の研究可能性・
新規性の切り込みどころ** を、実在論文（arXiv / Semantic Scholar）に接地した形で
提示し、学生自身が考えて絞り込むのを支援する。

> 現状の接地は **論文の abstract（要約）レベル**まで（本文は未参照）。詳細は §4.3。

---

## 1. 設計思想（なぜこの形にしたか）

### 1.1 なぜマルチエージェントか
単一の賢い LLM に一括で聞くのは強力なベースラインだが、本システムの狙いは
「生の賢さ」で上回ることではなく、次の3点で意思決定を助けることにある。

- **専門化**: 文献調査・課題発見・手法分析・評価を役割分担し、各役に専用の
  プロンプトと入出力スキーマを与える。巨大な万能プロンプトより改善・デバッグが局所化できる。
- **明示的な批評**: 生成役（分析）と評価役を分離し、単一 LLM が陥りがちな
  「過度に楽観的・迎合的」な出力を、評価役が突き返して是正する。
- **過程の可視化**: 「なぜその方向性がその評価なのか」を、根拠論文・評価スコア・
  批評履歴つきで提示する（1個の不透明な塊にしない）。

### 1.2 アーキテクチャの選択（2つの軸）
制御と情報共有を分けて考え、次を採用した。

- **制御 = 決定的コード（オーケストレータ）**: 実行順序をコードで固定 →
  再現性が高く、図で描けて説明しやすい（管理エージェントに動的判断させる方式は
  非決定的で本課題には過剰）。
- **情報共有 = ブラックボード（共有状態）**: 全エージェントが共有オブジェクト
  `ResearchState` を読み書き → 前段の出力だけを渡す「伝言ゲーム」で起きる情報欠落を防ぐ。

### 1.3 出力の粒度
「テーマ（完成案）」ではなく **「方向性（〇〇という方向）＋考える材料」** を出す。
完成品を渡すと学生が思考停止するため、素材を並べて考えさせる方針。

---

## 2. システム構成図

```
                       ┌─────────────────────────────┐
   学生の自由入力 ───▶ │   Orchestrator (決定的コード)  │
                       └─────────────────────────────┘
                          │   ▲ read / write
                          ▼   │        ┌──────────────────────────────┐
     ┌────────────────────────┼───────▶│  Blackboard: ResearchState    │
     │  ②面談    ①調査プラン   深掘り⇄評価│   - profile (関心像)          │
     │  Agent     Agent        Agents   │   - plan (俯瞰+切り口N個)      │
     └───┬──────────┬────────────┬──────│   - results[] (方向性ごとの    │
         │          │            │     │       素材+評価+参照論文)      │
         ▼          ▼            ▼     └──────────────────────────────┘
      逆質問で   切り口ごとに   arXiv/S2
      関心を絞る 英語クエリ生成  で実論文取得(RAG)


 実行フロー:
   ②面談 → ①調査プラン(俯瞰 + 互いに直交する切り口をN個 + 各切り口の英語検索クエリ)
        → 各切り口ごとに:  論文検索(RAG) → [ ③深掘り分析 ⇄ ④評価 ] の自己批評ループ
        → 比較表 + 各方向性の素材(参考文献つき) を出力
```

---

## 3. エージェントの責務と入出力

| エージェント | 役割 | 入力 | 出力(スキーマ) |
|---|---|---|---|
| **②面談** | 興味・関心を逆質問で具体化（スキルや制約は聞かない） | 自由入力＋回答 | `ClarifyingQuestions` → `StudentProfile` |
| **①調査プラン** | 分野を俯瞰し、互いに直交する切り口を N 個立て、各切り口に英語検索クエリを付ける | `StudentProfile` | `SurveyPlan`(overview + `Angle`×N) |
| **③深掘り分析** | 取得した実論文だけに接地して素材を書く（Reflexion の Actor） | `Angle` + 実論文 + 過去の批評 | `ResearchDirection` |
| **④評価** | 新規性と接地度で採点し、不足なら具体的に批評（Reflexion の Evaluator） | `ResearchDirection` + 実論文(abstract付き) | `DirectionAssessment` |

`ResearchDirection` が出す素材:
`overview / background / key_challenges / related_work / future_directions / novelty_opportunities`

各エージェントの入出力型は [schemas.py](theme_advisor/schemas.py) に定義し、
それらを束ねた `ResearchState` が Blackboard になる。

### 3.1 入出力例（実行例より）

**②面談 — 逆質問生成** `ask_clarifying_questions`
```
入力(raw_input): "MARLに興味があります。特に協調や社会シミュレーションへの応用に関心があります。"
出力(ClarifyingQuestions):
{ "questions": [
    "エージェント同士の協調で、どんな具体的シナリオを解決したいですか？",
    "社会シミュレーションはどの分野(交通/経済/環境など)に興味がありますか？",
    "MARL研究でどんな成果・インパクトを期待していますか？" ] }
```

**②面談 — 関心像の構造化** `build_profile`
```
入力: raw_input + 逆質問への回答テキスト
出力(StudentProfile):
{ "field": "人工知能・機械学習",
  "interests": ["MARL", "エージェントの協調", "社会シミュレーション", "LLM"],
  "focus": "協調と通信の具体シナリオ + 社会シミュレーションへの応用",
  "motivation": "協調・通信・社会構造シミュレーションの理論と応用を知りたい" }
```

**①調査プラン** `plan_survey`（N=3のうち2件を例示）
```
入力: StudentProfile
出力(SurveyPlan):
{ "overview": "MARLでは協調と通信の研究が活発で、社会構造のモデル化にも応用が広がる。",
  "angles": [
    { "title": "Theoretical Frameworks for Multi-Agent Cooperation",
      "rationale": "協調の理論的基盤に関心があるため",
      "query": "multi-agent reinforcement learning theory cooperation" },
    { "title": "Practical Applications of Social Simulation",
      "rationale": "社会シミュレーション応用に関心があるため",
      "query": "social simulation applications agent cooperation" } ] }
```

**③深掘り分析** `analyze_direction`（Reflexion の Actor）
```
入力: Angle + 取得した実論文(abstract付き) + 過去の批評(reflections)
出力(ResearchDirection):
{ "title": "Theoretical Frameworks for Multi-Agent Cooperation",
  "overview": "MARLにおける協調の理論的枠組みとアルゴリズムの開発が目指されている…",
  "background": "協調は複雑タスクを効率的に解くために重要で…",
  "key_challenges": ["限られた通信帯域での効果的な通信", "動的環境での合意形成"],
  "related_work": ["通信が協調を促進すると示したサーベイ (2203.08975)",
                   "エージェント間の相互作用で共同方策を学習するVPPを提案 (2004.08883)"],
  "future_directions": ["リアルタイム適応の通信メカニズム", "双方向チーム形成の理解"],
  "novelty_opportunities": ["通信効率を最大化する新アルゴリズム", "倫理的合意形成のフレームワーク"] }
```

**④評価** `evaluate_direction`（Reflexion の Evaluator）
```
入力: ResearchDirection + 実論文(abstract付き)
出力(DirectionAssessment):
{ "novelty_score": 4, "soundness_score": 5, "overall_score": 4,
  "verdict": "solid",
  "strengths": ["協調の理論に接地した新アルゴリズムの余地が明確"],
  "concerns": ["倫理的合意形成の具体化がやや弱い"],
  "critique": "" }              // needs_revision のときは③への具体的な改善指摘が入る
```

---

## 4. 工夫（採用した研究アイデア）

### 4.1 能動的ヒアリング（active elicitation）
入力を一発で受け取らず、面談エージェントが逆質問して関心を絞ってから走る。
「黙って一発回答する ChatGPT」との差別化点。

### 4.2 自己批評ループ（Reflexion）
`③深掘り分析`（Actor）⇄ `④評価`（Evaluator）を反復し、評価の批評を
**「反省文」としてエピソード記憶に蓄積** して次の分析に渡す（Reflexion / Self-Refine 系）。

- `verdict == needs_revision` の間だけ、最大 `MAX_REVISIONS` 回まで再分析。
- **ベスト版保持**: 最も総合スコアが高かった版を最終結果に残す（再分析で悪化しても上書きしない）。
- **早期打ち切り**: 再分析でスコアが改善しなければ上限を待たず停止（無駄なループを回さない）。

実装は [orchestrator.py: refine_direction](theme_advisor/orchestrator.py)。

### 4.3 実論文への接地（RAG）
`①調査プラン` が切り口ごとに英語検索クエリを生成 → [retrieval.py](theme_advisor/retrieval.py)
が arXiv / Semantic Scholar から実論文（title・abstract）を取得 → `③深掘り分析` の
プロンプトに注入し、**related_work は取得論文だけに基づく（引用の創作を禁止）**。
`④評価` にも abstract を渡し、**接地しているか（一般論でないか）を実際に検証**させる。

これにより「LLM がクエリを作る → 実際に論文を引く → その実データだけを根拠に
書かせ・評価させる」という検索拡張生成（RAG）の標準形になっている。

> **⚠️ 現状の重要な制約：参照しているのは「abstract（要約）」までで、論文本文は読んでいない。**
> 取得しているのは各論文の title と abstract のみで、PDF・本文（手法・実験・結果・
> limitations など）は取得も参照もしていない。したがって生成される素材は
> **「要約レベルの理解」に基づくもの**であり、深さには原理的な上限がある。
> 本文まで読み込む **本文RAG は Phase 3（予定）** で対応する（§10）。

---

## 5. 評価の校正（重要）

`④評価` の採点は [agents.py](theme_advisor/agents.py) の `_EVALUATOR_SYS` に定義。

- **novelty_score**（新規性の余地, 1–5）: 既存研究と差別化できる切り込みが明確で独自か。
- **soundness_score**（妥当性・深さ, 1–5）: **提示論文に接地しているか**。related_work が
  具体的な論文（arXiv ID / タイトル）を挙げ内容に即していれば最低でも 4。
- **鉄則**: 「一般論だ」等の抽象的批判を禁止し、批判は必ず
  『どの記述が、どの論文(ID)のどの内容と食い違う／取りこぼしているか』を名指しで書かせる
  （名指しできない批判では減点しない）。→ 中身を読まないテンプレ批判を防ぐ。
- **判定(verdict)**: `solid`(novelty≥4 かつ soundness≥3) / `needs_revision` / `weak`。

> 補足: abstract のみに接地する現状では素材の深さに天井があるため、方向性間の
> スコア差は付きにくい。より深い差別化は本文（手法・結果・limitations）まで読む
> **本文RAG（Phase 3）** で実現する想定。

---

## 6. 論文検索（RAG）ソース

| ソース | キー | 特徴 |
|---|---|---|
| **arXiv**（デフォルト） | 不要 | CS/ML中心・プレプリント・abstract直取り |
| **Semantic Scholar** | 任意（**推奨**） | メタ情報が豊富。キー無しは 429 が出やすい |
| **OpenAlex**（フォールバック） | 不要 | 上記が0件/失敗時に自動で使用（全分野・堅牢） |

- どちらの主ソースでも、検索0件/失敗時は OpenAlex に自動フォールバック。
- Semantic Scholar のキーは `.env` に `SEMANTIC_SCHOLAR_API_KEY=...` を書くと
  自動で `x-api-key` に載る（レート制限が緩む）。
- レート制限対策として User-Agent 付与＋429 の指数バックオフ再試行を実装。

---

## 7. 使い方

```bash
conda env create -f environment.yml   # 初回のみ
conda activate theme-advisor
cp .env.example .env                   # OPENAI_API_KEY を記入
python -m theme_advisor.main                          # 論文ソース: arXiv (デフォルト)
python -m theme_advisor.main --source semanticscholar # Semantic Scholar を使う
```

対話で「興味のある分野・関心」を入力 → 面談の逆質問に答える →
関心像・分野の俯瞰・方向性の比較表・各方向性の詳細（参考文献つき）が出力される。

---

## 8. 設定（.env / config.py）

| キー | 既定 | 説明 |
|---|---|---|
| `OPENAI_API_KEY` | – | 必須 |
| `MODEL` | `gpt-4o-mini` | 構造化出力対応モデル |
| `SOURCE` | `arxiv` | `arxiv` / `semanticscholar`（CLIの `--source` でも指定可） |
| `SEMANTIC_SCHOLAR_API_KEY` | – | 任意（S2利用時に推奨） |
| `NUM_DIRECTIONS` | `3` | 立てる切り口の数 |
| `PAPERS_PER_DIRECTION` | `5` | 各切り口で取得する論文数 |
| `MAX_REVISIONS` | `2` | 自己批評ループの最大やり直し回数 |

---

## 9. ファイル構成

| ファイル | 役割 |
|---|---|
| `theme_advisor/schemas.py` | エージェント間データ型 + Blackboard (`ResearchState`) |
| `theme_advisor/agents.py` | 4種のエージェント（専用プロンプト+出力スキーマ） |
| `theme_advisor/retrieval.py` | 論文検索（arXiv / Semantic Scholar / OpenAlex） |
| `theme_advisor/orchestrator.py` | 決定的な制御フロー + Reflexion ループ |
| `theme_advisor/llm.py` | OpenAI 構造化出力の共通呼び出し口 |
| `theme_advisor/display.py` | rich による比較表・詳細表示 |
| `theme_advisor/main.py` | CLI エントリポイント |

---

## 10. 開発フェーズ

- **Phase 1**（済）: マルチエージェント骨格 + 能動的ヒアリング + Reflexion 自己批評ループ
- **Phase 2**（済）: 実論文検索による接地（RAG, arXiv / Semantic Scholar）+ 評価の校正
- **Phase 3**（予定）: **本文RAG** — PDF取得・パース・章単位チャンク検索で、手法・結果・
  limitations まで読み込み、素材の深さと方向性間の差別化を強化
- **将来**: 本システムの LangGraph 版（状態遷移図の自動生成）

---

## 11. 付録: 各エージェントのシステムプロンプト（全文）

> 実体は [agents.py](theme_advisor/agents.py) が正（README は説明用のスナップショット）。
> 各エージェントは下の system プロンプトに加え、入力データ（プロフィールや論文の JSON）を
> user メッセージとして受け取り、出力は対応する Pydantic スキーマに構造化される。

### ②面談 — 逆質問生成 `_INTERVIEWER_SYS`
```
あなたは学生の研究テーマ探索を支援する面談担当エージェントです。
学生の最初の記述は往々にして興味が漠然としています。
どの研究の方向性を深掘りすべきかを絞り込むために、興味・関心を具体化する
鋭い逆質問を2〜3個だけ作ってください。
(スキルや使える期間などの制約は聞かないこと。あくまで「何に興味があるか/何を面白いと思うか」を掘る。)
```

### ②面談 — 関心像の構造化 `_PROFILE_SYS`
```
あなたは面談担当エージェントです。
学生の最初の記述と逆質問への回答をもとに、学生の関心像(StudentProfile)を構造化してください。
分野・興味・関心の焦点・研究で知りたいこと、を読み取れる範囲でまとめること。
スキルや制約は扱いません。
```

### ①調査プラン `_SURVEY_SYS`（`{n}` は切り口の数）
```
あなたは調査プランを立てるエージェントです。
学生の関心像をもとに、その分野で「今どんな研究が行われているか」を俯瞰し、
学生が深掘りする価値のある研究の方向性(切り口)を {n} 個立ててください。

重要:
- {n} 個の切り口は必ず「互いに直交」させること。同じ話題の言い換えは禁止。
  例として、理論寄り/応用寄り/評価・ベンチマーク/学際・異分野融合 のように軸をずらす。
- 各切り口には、その方向の論文を arXiv で引くための英語キーワード列(query)を付けること。
  query は検索に効く具体的な専門用語を3〜6語で(日本語の直訳ではなく英語の技術用語)。
```

### ③深掘り分析 `_ANALYST_SYS`（Reflexion の Actor）
```
あなたは研究の方向性を深掘りする分析エージェントです。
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
前回より深く・新規性の在り処が明確になるように分析し直してください。
```

### ④評価 `_EVALUATOR_SYS`（Reflexion の Evaluator）
```
あなたは研究の方向性を評価する査読者です。
提示された「方向性の分析(素材)」を、下の abstract 付き実在論文と照らして採点してください。

# novelty_score: 新規性の余地(既存研究と差別化できる切り込みが明確で独自か)
  5 = 既存研究と明確に差別化された独自の切り込みが複数あり、具体的
  4 = 明確な切り込みが1つはある
  3 = ありそうだが一般的("LLMと融合"など誰でも言えるレベル)
  2 = ほぼ既存研究の焼き直し   / 1 = 新規性が見当たらない

# soundness_score: 妥当性・深さ(提示論文に接地しているか)
  5 = 提示論文の中身を的確に踏まえ、課題・関連研究が具体的で深い
  4 = 提示論文を引用し内容にほぼ即して整理できている(多少の粗さは許容)
  3 = 論文への言及はあるが表面的、または一部が一般論
  2 = 論文にほぼ接地せず一般論に終始   / 1 = 整理が不正確、または存在しない論文への言及

# 採点の鉄則(重要)
- soundness は「実在論文に接地しているか」で決める。related_work が具体的な論文
  (arXiv ID やタイトル)を挙げ abstract に沿って書けているなら soundness は最低でも 4。
- 「一般論だ」「具体性がない」等の抽象的な批判は禁止。批判するなら『どの記述が、
  どの論文(ID)の abstract のどの内容と食い違う/取りこぼしているか』を名指しで書くこと。
  名指しできないなら減点しないこと。
- 分析の質が方向性ごとに違えば、スコアも必ず差をつけること。
- strengths と concerns は必ず両方埋めること。

# 判定(verdict)
- solid: novelty >= 4 かつ soundness >= 3。素材として十分使える。
- weak: novelty <= 2 または soundness <= 2。
- needs_revision: 上記以外で、名指しできる具体的な改善点が実在する場合のみ。

needs_revision の場合、critique には どの論文(ID)のどの内容をどう反映すれば
良くなるかを名指しで具体的に書くこと(抽象的な指示は禁止)。
```
