# AWS Cost Cutter

stg と prd の API のタスク、RDS、NAT インスタンスを、手元から好きなときに止めて動かすスクリプトです。

stg と prd は、EventBridge Scheduler が決めた時刻に止めて動かします（時刻は `docs/design/architecture.md` の 4.1章。stg は 12:00〜翌 3:00、prd は 9:00〜24:00）。時間外に使いたいとき、早めに止めたいときに、このスクリプトを使います。

環境にまだないもの（ECS のクラスター、RDS）は飛ばします。

## 準備

IAM Identity Center にログインしておきます。プロファイルは、ほかの入口（`mk/aws.mk`）と同じく、環境変数 `AWS_PROFILE` があればそれを、なければ `realtime-chat-<環境>` を使います。スクリプトは始めに使うプロファイルを表示します。

```bash
make -C backend aws-login ENV=stg
```

ログインの期限が切れていると、スクリプトは何も変えずに止まり、ログインのコマンドを表示します。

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

prd は `ENV=prd` にします。

```bash
make aws-down ENV=prd
```

`make` を使わずに、直接動かすこともできます。

```bash
MODE=up ENV=stg ./scripts/aws_cost_cutter/main.sh
```

### 変数

| 変数 | 意味 | 既定値 |
|---|---|---|
| `MODE` | `up`（起動）か `down`（停止） | なし（必須） |
| `ENV` | 環境。`stg` か `prd` | `stg` |
| `AWS_PROFILE` | AWS のプロファイル | `realtime-chat-<ENV>` |
| `WITH_ECS` | `up` のとき、API のタスクも起動するか | `true` |
| `DESIRED_COUNT` | `up` のときの API のタスク数 | stg は `1`、prd は `2` |

RDS と NAT インスタンスだけを起動する（マイグレーションを手で動かすときなど）：

```bash
MODE=up WITH_ECS=false ./scripts/aws_cost_cutter/main.sh
```

## 動き

| 対象 | 名前 | `down` | `up` |
|---|---|---|---|
| ECS のサービス | `rc-api-<ENV>`（クラスター `rc-<ENV>`） | タスク数を 0 | NAT が動くのを待ってから、タスク数を `DESIRED_COUNT` |
| RDS | `rc-db-<ENV>` | `available` なら止める | `stopped` なら起動する |
| NAT インスタンス | Name タグが `rc-nat-*-<ENV>` | `running` なら止める | `stopped` なら起動する |

- 止まりかけ、起動しかけのものは飛ばします。少し待ってから、もう一度動かしてください
- 1つの対象が失敗しても、ほかの対象は続けます。最後に失敗した対象を一覧にし、終了コード 1 で終わります。`up` で RDS か NAT の起動が失敗したときは、API のタスクは起動しません
- `up` が待つのは NAT だけです（1分ほど）。API のタスクは、起動のときに NAT を通ってイメージとシークレットを取るので、NAT の後に起動します
- RDS は待ちません。DB にはリクエストのたびに接続し、ALB のヘルスチェックは DB を使わないので、RDS が起動中でもタスクは起動します。RDS が使えるようになるまでの数分から10分ほどは、API がエラーを返します

## 気をつけること

- 止めている間に `backend/` を変える PR を develop にマージすると、デプロイ（deploy-stg）は RDS が止まっているのを見て、配置せずに失敗で終えます。起動してから、GitHub の Actions で deploy-stg を develop で Run workflow して動かし直してください
- 時間外に起動したものは、次の止める時刻（stg は 3:00、prd は 0:00）のスケジュールが止めます
- `up` で戻す API のタスク数は、stg が 1、prd が 2（1a と 1c に1つずつ）です
