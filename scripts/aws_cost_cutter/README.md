# AWS Cost Cutter

stgとprdのAPIのタスク、RDS、NATインスタンスを、手元から好きなときに止めて動かすスクリプトです。

stgとprdはEventBridge Schedulerが決めた時刻に止めて動かします（時刻は`docs/design/architecture.md`の4.1章。stgとprdは12:00〜翌3:00）。時間外に使いたいとき、早めに止めたいときに、このスクリプトを使います。

環境にまだないもの（ECSのクラスター、RDS）は飛ばします。

## 準備

プロファイルはほかの入口（`mk/aws.mk`）と同じく、環境変数`AWS_PROFILE`があればそれを、なければ`rc-terraform-<環境>`を使います。スクリプトは始めに使うプロファイルを表示します。IAM Identity Centerのプロファイルなら、先にログインしておきます。

```bash
make -C backend aws-login ENV=stg
```

認証情報が使えない（ログインの期限が切れているなど）と、スクリプトは何も変えずに止まり、ログインのコマンドを表示します。

## 使い方

リポジトリの直下で動かします。始める前に止めるものと動かすものを表示し、`yes`と入力すると続けます。

起動する：

```bash
make aws-up ENV=stg
```

止める：

```bash
make aws-down ENV=stg
```

prdは`ENV=prd`にします。

```bash
make aws-down ENV=prd
```

`make`を使わずに直接動かすこともできます。

```bash
MODE=up ENV=stg ./scripts/aws_cost_cutter/main.sh
```

### 変数

| 変数 | 意味 | 既定値 |
|---|---|---|
| `MODE` | `up`（起動）か`down`（停止） | なし（必須） |
| `ENV` | 環境。`stg`か`prd` | `stg` |
| `AWS_PROFILE` | AWSのプロファイル | `rc-terraform-<ENV>` |
| `WITH_ECS` | `up`のとき、APIのタスクも起動するか | `true` |
| `DESIRED_COUNT` | `up`のときのAPIのタスク数 | stgは`1`、prdは`2` |

RDSとNATインスタンスだけを起動する（マイグレーションを手で動かすときなど）：

```bash
MODE=up WITH_ECS=false ./scripts/aws_cost_cutter/main.sh
```

## 動き

| 対象 | 名前 | `down` | `up` |
|---|---|---|---|
| ECSのサービス | `rc-api-<ENV>`（クラスター`rc-<ENV>`） | タスク数を0 | NATが動くのを待ってから、タスク数を`DESIRED_COUNT` |
| RDS | `rc-db-<ENV>` | `available`なら止める | `stopped`なら起動する |
| NATインスタンス | Nameタグが`rc-nat-*-<ENV>` | `running`なら止める | `stopped`なら起動する |

- 止まりかけ、起動しかけのものは飛ばします。少し待ってから、もう一度動かしてください
- 1つの対象が失敗しても、ほかの対象は続けます。最後に失敗した対象を一覧にし、終了コード1で終わります。`up`でRDSかNATの起動が失敗したときは、APIのタスクは起動しません
- `up`が待つのはNATだけです（1分ほど）。APIのタスクは起動のときにNATを通ってイメージとシークレットを取るので、NATの後に起動します
- RDSは待ちません。DBにはリクエストのたびに接続し、ALBのヘルスチェックはDBを使わないので、RDSが起動中でもタスクは起動します。RDSが使えるようになるまでの数分から10分ほどは、APIがエラーを返します

## 気をつけること

- 止めている間に`backend/`を変えるPRをdevelopにマージすると、デプロイ（deploy-stg）はRDSが止まっているのを見て、配置せずに失敗で終えます。起動してから、GitHubのActionsでdeploy-stgをdevelopでRun workflowして動かし直してください
- 時間外に起動したものは、次の止める時刻（3:00）のスケジュールが止めます
- `up`で戻すAPIのタスク数は、stgが1、prdが2（1aと1cに1つずつ）です
