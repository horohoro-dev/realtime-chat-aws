# ADR-0013：Lambdaの関数をlambrollで作って更新し、呼び出し側は別名currentで呼ぶ

- 状態：決定
- 日付：2026-12-16

## 背景

添付の処理とプロフィール画像のLambdaの関数（6つ）は、コンテナイメージで動きます。関数を作るにはECRにイメージが要ります。

Terraformで関数を作ると、applyの時点でECRにイメージがなければ、関数を作れずにapplyが止まります。ECRのリポジトリもTerraformで作るので、新しい環境では、リポジトリを作るapply、イメージの手での登録、残りのapplyと、手順が分かれます。stgやprdのような環境をTerraformで同じように作れるという目的に合いません。

ECSのサービスとタスク定義は、すでにecspressoで管理しています。Terraformは土台（ロール、リポジトリ、Parameter Storeの値）を作り、ecspressoがアプリの配置を受け持ちます。

## 決定

- Lambdaの関数の作成と更新は、デプロイのワークフローが[lambroll](https://github.com/fujiwara/lambroll)の`lambroll deploy`で行います。設定は`backend/ops/<まとまり>/<関数>/lambroll/<env>/function.json`に置きます。環境ごとの値は、Terraformが置いた`/realtime-chat/<env>/lambroll/*`から読みます。
- Terraformは関数を作りません。実行ロール、ECRのリポジトリとそのポリシー、ロググループ、EventBridgeのルール、関数を呼ぶ許可を作ります。
- `lambroll deploy`はデプロイのたびに版を発行し、別名`current`を付け替えます。Step Functions、EventBridge、APIは、`current`の付いたARNか名前で関数を呼びます。`lambroll rollback`で前の版に戻せます。
- EventBridgeがscan-resultの関数を呼ぶ許可（`aws_lambda_permission`）はTerraformに置き、別名`current`に付けます。別名ができる前は作れないので、新しい環境では次の順で作ります（[Terraformを手元から動かす手順](../operations/terraform-local.md)の5）。
  1. applyする（許可の作成だけが失敗する）
  2. デプロイのワークフローで、関数と別名を作る
  3. もう一度applyする

## 検討した案

### Terraformで関数を作り、イメージは手で先に登録する

- 良い点：関数の設定がTerraformにまとまります。
- 採らなかった理由：新しい環境では、ECRのリポジトリだけを`-target`でapplyし、手でイメージを登録してから残りをapplyすることになります。環境を作る手順がTerraformだけで済みません。

### Terraformで、applyの中でイメージをビルドして登録する

- 良い点：一度のapplyで関数まで作れます。
- 採らなかった理由：applyする端末にDockerが要り、ビルドの処理（`local-exec`か、Dockerのprovider）がTerraformに入ります。イメージの更新はデプロイのワークフローが行うので、ビルドの仕組みが2か所に分かれます。

### 関数を呼ぶ許可もデプロイのワークフローで作る

- 良い点：新しい環境でも、applyが1回で済みます。
- 採らなかった理由：lambrollは関数を呼ぶ側の設定を扱わず、ほかの道具に任せる立場です。許可はEventBridgeのルールと対になるので、ルールと同じTerraformに置きます。

### 別名を使わず、最新のコード（`$LATEST`）を呼ぶ

- 良い点：呼び出し側に別名を書かずに済み、版がたまりません。
- 採らなかった理由：`lambroll rollback`で前の版に戻せません。戻すには、前のcommitでデプロイし直すことになります。

## 結果

良くなること：

- 新しい環境でも、ECRのイメージを先に用意せずにapplyできます。
- 関数の設定とイメージを、ECSと同じく、デプロイのワークフローだけが変えます。
- `lambroll rollback`で前の版に戻せます。

悪くなること：

- 新しい環境では、applyを2回します。
- 関数の設定（メモリ、タイムアウト、環境変数など）がTerraformから`function.json`に移り、Terraformのplanには出ません。
- 古い版を消すために、デプロイのロールに版の削除の権限が要ります（`--keep-versions 3`）。
