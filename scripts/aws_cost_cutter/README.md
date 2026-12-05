# AWS Cost Cutter

stg の API のタスク、RDS、NAT インスタンスを、手元から好きなときに止めて動かすスクリプトです。

夜間と休日は、EventBridge Scheduler が決めた時刻に止めて動かします（時刻は `docs/design/architecture.md` の4章）。時間外に stg を使いたいとき、早めに止めたいときに、このスクリプトを使います。

## 準備

IAM Identity Center にログインしておきます。プロファイルは、ほかの入口（`mk/aws.mk`）と同じ `realtime-chat-<環境>` です。

```bash
make -C backend aws-login ENV=stg
```

## 使い方

リポジトリの直下で動かします。始める前に、止めるものと動かすものを表示し、`yes` と入力すると続けます。

起動する：

```bash
make aws-up ENV=stg
```

止める：

```bash
make aws-down ENV=stg
```

`make` を使わずに、直接動かすこともできます。

```bash
MODE=up ENV=stg ./scripts/aws_cost_cutter/main.sh
```

### 変数

| 変数 | 意味 | 既定値 |
|---|---|---|
| `MODE` | `up`（起動）か `down`（停止） | なし（必須） |
| `ENV` | 環境。今は `stg` だけ | `stg` |
| `AWS_PROFILE` | AWS のプロファイル | `realtime-chat-<ENV>` |
| `WITH_ECS` | `up` のとき、API のタスクも起動するか | `true` |
| `DESIRED_COUNT` | `up` のときの API のタスク数 | `1` |

RDS と NAT インスタンスだけを起動する（マイグレーションを手で動かすときなど）：

```bash
MODE=up WITH_ECS=false ./scripts/aws_cost_cutter/main.sh
```

## 動き

| 対象 | 名前 | `down` | `up` |
|---|---|---|---|
| ECS のサービス | `rc-api-<ENV>`（クラスター `rc-<ENV>`） | タスク数を 0 | RDS と NAT が動くのを待ってから、タスク数を `DESIRED_COUNT` |
| RDS | `rc-db-<ENV>` | `available` なら止める | `stopped` なら起動する |
| NAT インスタンス | Name タグが `rc-nat-*-<ENV>` | `running` なら止める | `stopped` なら起動する |

- 止まりかけ、起動しかけのものは飛ばします。少し待ってから、もう一度動かしてください
- `up` は RDS が使えるようになるまで待ちます。数分から10分ほどかかります
- API のタスクは、NAT を通ってイメージとシークレットを取り、RDS に接続するので、RDS と NAT の後に起動します

## 気をつけること

- 止めている間は、NAT と RDS が止まっているので、`backend/` を変える PR を develop にマージしても、デプロイ（deploy-stg）は API のタスクを起動できずに失敗する見込みです。起動してから、GitHub の Actions で deploy-stg を develop で Run workflow して動かし直してください
- RDS は止めてから7日たつと、自動で起動します。毎日 22:00 のスケジュールが、また止めます
