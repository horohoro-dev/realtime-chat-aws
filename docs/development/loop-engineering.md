# issueループでの開発の進め方

作成日：2026-11-24
更新日：2026-12-06

GitHubのissue、Codex、Claude Codeを組み合わせて、issueの計画からPRのレビュー対応までをClaude Codeに繰り返させる仕組みです。PRのマージだけは人が行います。

## 1. 要点

- 作業は1つのPRで終わる大きさのissueに分けます。issueには要件と完了要件を細かく書きます。タスクの一覧の1行だけを渡すと、前提が足りずに実装がぶれ、PRも大きくなるからです。
- Claude Codeはissueと設計文書から実装します。
- PRを出す前に、Claude Codeの`code-review`スキルで差分をレビューし、指摘を先に直します。`code-review`には回数の上限がありません。
- PRには`Fixes #<issue>`を書きます。PRはCodex code review（CodexのGitHub連携）がレビューします。レビューの基準はリポジトリ直下の`AGENTS.md`の「Code Review Rules」にあり、CodexはP0とP1の指摘だけを書きます。Codexのレビューは1つのPRにつき1回だけです。Codexの使用量の上限でループが止まらないようにするためです。
- Claude CodeはCodexの指摘を採るかどうかを判断して直します。直したあと、Codexに再レビューは頼みません。CIが通れば、PRに`loop:awaiting-merge`のラベルを付けて、次のissueに進みます。
- Codexが使用量の上限でレビューしなかったときは、そのPRを置いて次のissueに進みます。上限が戻ったら、そのPRのレビューを頼み直します。
- PRはdevelopに向けます。マージは人が行います。developにマージされると、ループはそのissueの作業を終えたとみなし、そのissueに依存していたissueに着手できるようになります。
- issueが閉じるのは、developをmainにマージしたときです。GitHubは既定のブランチ（main）へのマージでだけ`Fixes #`のissueを閉じます。

## 2. 流れ

| 順 | 担当 | すること |
|---|---|---|
| 1 | 人とClaude Code | 設計を決め、`docs/design/`に書く |
| 2 | Claude Code（`/tasks-to-issues`） | 設計をissueに分ける。人が一覧を確かめてから登録し、`loop:ready`を付ける |
| 3 | Claude Code（`/issue-loop`） | 依存のPRがすべてdevelopにマージされたissueを選び、issueごとにdevelopから作業ツリーを作って実装する。依存のないissueは同時に4つまで進める |
| 4 | Claude Code（`code-review`） | 作業ブランチの差分をレビューし、指摘を判断して直す。1回だけ |
| 5 | Claude Code | developに向けたPRを作る |
| 6 | Codex | PRを自動でレビューする。自動でレビューされなければ、Claude Codeが`@codex review`で1回だけ頼む。使用量の上限でレビューされなければ、ループは3に戻って次のissueに進み、上限が戻ってから頼み直す |
| 7 | Claude Code | 指摘を判断して直し、pushする。再レビューは頼まず、CIが通るまで直す |
| 8 | Claude Code | PRに`loop:awaiting-merge`を付け、3に戻る。着手できるissueがなくなったら、マージ待ちと依存待ちの一覧を報告して止まる |
| 9 | 人 | マージ待ちのPRを読み、マージする。止まっていたループをもう一度動かす |

PRの前のレビューとPRのレビューの違いは次のとおりです。`code-review`は速く回せますが、指摘がPRに残りません。Codexは実装を書いたClaude Codeとは別のモデルのレビュアーで、指摘がPRに残ります。そのためPRのレビューは省きません。

| | `code-review`（PRの前） | Codex（PR） |
|---|---|---|
| 待ち時間 | 数分。pushの必要がない | 1回数分〜20分 |
| 回数 | 1つのPRにつき1回 | 1つのPRにつき1回 |
| 回数の上限 | なし | ChatGPTのプランの使用量で決まる |
| 指摘の記録 | 手元だけ。採らなかった指摘はPRの「人が確認してほしい点」に書く | PRに残る |

Codexの指摘を直したあとのコミットは、Codexがレビューしていません。人はマージの前に、レビューのあとのコミットの差分を読みます。

## 3. ファイル

| ファイル | 役割 |
|---|---|
| `.claude/skills/issue-loop/SKILL.md` | ループの1回分の手順と、守ること |
| `.claude/skills/tasks-to-issues/SKILL.md` | 設計やタスクの一覧をissueに分ける手順 |
| `.github/ISSUE_TEMPLATE/task.yml` | issueの項目（背景、要件、完了要件、対象外、依存するissue、参照する設計文書） |
| `.github/pull_request_template.md` | PRの項目。1行目が`Fixes #` |
| `AGENTS.md` | Codexのレビューの基準（「Code Review Rules」） |
| `.claude/scripts/wait-codex-review.sh` | PRのcommitへのCodexのレビューが終わるまで待ち、結果を出す |
| `.claude/settings.json` | ループに要る`gh`の許可。マージと承認の拒否。編集ごとの整形と、応答を終える前の検査のhook（[contributing.mdの3章](contributing.md)） |
| `docs/development/frontend-rules.md`、`backend-rules.md` | 実装のときに従う書き方の決まりと、Biomeとruffのルールの意図 |

## 4. ラベル

| ラベル | 付ける先 | 意味 |
|---|---|---|
| `loop:ready` | issue | ループが着手してよい。PRがdevelopにマージされたら、ループが外す |
| `loop:in-progress` | issue | ループが作業中、またはPRがdevelopへのマージ待ち。PRがdevelopにマージされたら、ループが外す |
| `loop:needs-human` | issue | ループでは進められない。理由はissueのコメントにある |
| `loop:awaiting-merge` | PR | レビュー対応が済み、人のマージを待つ |
| `awaiting-main` | issue | 作業が済み、developにマージ済み。mainへのマージ待ち。PRがdevelopにマージされたら、ループが付ける |

## 5. 最初の準備

1. chatgpt.comのCodexの設定でGitHubのリポジトリをつなぎ、Review codeのAutomatic reviewをオンにします。Codexを使うにはChatGPTの有料のプラン（Plus以上）が要ります。Review triggerでdevelopに向けたPRでもレビューが動くようにします。
2. `gh auth login`でGitHubにログインし、リポジトリ直下で`make labels`を実行して、5つのラベルを作ります。中身は`gh label create --force`で、何度実行しても同じ状態になります。

3. mainのブランチ保護（[contributing.mdの1章](contributing.md)）を設定します。必須チェックの`ci-result`はCIのワークフロー（`.github/workflows/ci.yml`）が報告するものなので、ワークフローを入れる前はPRを必須にし、直接のpushと強制pushを禁止するところまでにします。`ci-result`を必須チェックに足すのは、ci.ymlをmainにマージし、`ci-result`が一度報告されてからです。

## 6. 動かし方

- **issueを作る**：Claude Codeで`/tasks-to-issues docs/design/architecture.md`のように頼みます。登録の前に一覧を見せるので、確かめてから了承します。
- **ループを回す**：Claude Codeで`/issue-loop`を動かします。着手できるissueがなくなると止まります。
- **寝ている間に回す**：クラウドのセッション（claude.ai/code）で`/issue-loop`を動かします。ローカルでは許可していないコマンドで確認が出て止まることがあります（使用量の上限が戻るまで待つ`sleep`など）。
- **マージのあと**：人がマージ待ちのPRをdevelopにマージしたら、もう一度`/issue-loop`を動かします。ループは最初にマージされたPRのissueから`loop:in-progress`と`loop:ready`を外し、mainへのマージ待ちを表す`awaiting-main`を付けます。PRの本文に、マージの後に人がすること（applyの後の確認など）が書いてあれば、`awaiting-main`は付けず、ループの報告に挙げます。人が確かめ終えたら、人が付けます。issueはdevelopをmainにマージしたときに閉じます。

## 7. マージを人に残すための守り

| 守り | 内容 | 限界 |
|---|---|---|
| skillの指示 | `issue-loop`の「守ること」で、マージ、自動マージ、承認を禁じている | 指示なので、守られないことがありうる |
| settings.jsonのdeny | `gh pr merge`、`gh pr review`、`gh api`でのマージと自動マージを拒否する | `python`や`node`など許可したコマンドを通せば同じことができる。誤操作を減らすためのもの |
| ブランチ保護 | PRを必須にし、`ci-result`の成功を必須にする | Claude Codeは人と同じGitHubのアカウントで動くので、GitHubの側でマージだけをClaude Codeに禁じることはできない |

マージの前には人がPRの差分を読みます。とくに`.github/`、`.claude/`、`infra/`と、PRの「人が確認してほしい点」に挙がったところを見ます。

## 8. 費用と時間の目安

- 1つのissueで、`code-review`に数分、Codexのレビューの待ちに数分〜20分、指摘を直したあとのCIの待ちに数分かかります。
- Codexのレビューは1つのPRにつき1回です。ChatGPTのプランの使用量から引かれ、5時間ごとと週ごとの上限があります。上限に当たったときは、上限が戻るまでほかのissueを進めます。
- トークンを抑えるため、実装はサブエージェント（SonnetかOpus）に分け、メインのセッションは判断とレビュー対応に使います。
