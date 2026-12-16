# ADR-0013：Lambdaの関数をlambrollで作って更新し、呼び出し側は別名currentで呼ぶ

- 状態：決定
- 日付：2026-12-16

## 背景

添付の処理とプロフィール画像のLambdaの関数（6つ）は、コンテナイメージで動きます。関数を作るにはECRにイメージが要ります。

### それまでの形

- Terraform（`infra/modules/aws/lambda`）が関数を作っていました。作るときのイメージは、`data "aws_ecr_image"`でECRのいちばん新しいイメージを探して使い、その後のイメージの変化は`ignore_changes`で無視していました。
- イメージの更新は、デプロイのワークフローが`aws lambda update-function-code`で行っていました。
- 呼び出し側（Step Functions、EventBridge、API）は、別名を付けずに関数を呼んでいました（Step Functionsは`:$LATEST`）。

### 起きた問題

プロフィール画像の関数（avatar-image）を足した変更をprdに出すとき（#338）、次のことが起きました。

1. prdには、avatar-imageのECRのリポジトリがまだありませんでした。リポジトリはTerraformが作るので、イメージを先に登録できませんでした。
2. prdでplanを作ると、`reading ECR Images: couldn't find resource`で止まりました。`data "aws_ecr_image"`はplanの時点でイメージを読むので、空のリポジトリでは値を返せません。
3. 避けるには、ECRのリポジトリだけを`-target`でapplyし、手でイメージを登録してから、残りをapplyすることになります。

Terraformを使うのは、stgやprdのような環境を同じ手順で作るためです。新しい環境を作るときだけ手作業が要る形では、その目的に合いません。

問題の元は、関数を作るのに「ECRのリポジトリ → イメージ → 関数」の順番が要り、リポジトリと関数はTerraformが、イメージはワークフローか人が受け持っていたことです。1回のapplyの中に、Terraformの外の作業（イメージの登録）が挟まっていました。

ECSのサービスとタスク定義は、すでにecspressoで管理しています。Terraformは土台（ロール、リポジトリ、Parameter Storeの値）を作り、ecspressoがアプリの配置を受け持ちます。Lambdaも同じ分け方にできます。

## 決定

- Lambdaの関数の作成と更新は、デプロイのワークフローが[lambroll](https://github.com/fujiwara/lambroll)の`lambroll deploy`で行います。設定は`backend/ops/<まとまり>/<関数>/lambroll/<env>/function.json`に置きます。環境ごとの値は、Terraformが置いた`/realtime-chat/<env>/lambroll/*`から読みます。
- Terraformは関数を作りません。実行ロール、ECRのリポジトリとそのポリシー、ロググループ、EventBridgeのルール、関数を呼ぶ許可を作ります。
- `lambroll deploy`はデプロイのたびに版を発行し、別名`current`を付け替えます。Step Functions、EventBridge、APIは、`current`の付いたARNか名前で関数を呼びます。`lambroll rollback`で前の版に戻せます。
- EventBridgeがscan-resultの関数を呼ぶ許可（`aws_lambda_permission`）はTerraformに置き、別名`current`に付けます。別名ができる前は作れないので、新しい環境では次の順で作ります（[Terraformを手元から動かす手順](../operations/terraform-local.md)の5）。
  1. applyする（許可の作成だけが失敗する）
  2. デプロイのワークフローで、関数と別名を作る
  3. もう一度applyする

### これで問題が解ける理由

- Terraformは、関数もイメージも参照しなくなります。ECRのリポジトリは空のまま作れるので、イメージがなくてもplanとapplyが通ります。
- 「リポジトリ → イメージ → 関数」の後ろの2つは、デプロイのワークフローの中で続けて行います。stgはイメージをビルドしてpushしてから、prdはstgのイメージを写してから、`lambroll deploy`を動かします。`lambroll deploy`は、関数がなければ作り、あれば更新します。順番がワークフローの中で閉じるので、人がイメージを先に登録する必要がなくなります。
- 残る順番は、関数を呼ぶ許可だけです。許可は関数の別名に付けるので、別名を作るデプロイの後でないと作れません。これを「apply、デプロイ、もう一度apply」で受けます。手作業はなく、Terraformとワークフローを決まった順に動かすだけで済みます。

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

### 移すときに起きたこと：planの循環

すでにある環境（stg）でこの変更をapplyするとき、同じapplyで次の2つが起きます。

- 関数を`removed`でTerraformの管理から外す（stateから消すだけで、AWSの関数は残す）
- scan-resultを呼ぶ許可を作り直す（`qualifier = "current"`が加わるので、置き換えになる）

最初の変更（#343）では、作り直しの間に許可がなくなる時間を避けようとして、許可に`create_before_destroy`を付けていました。stgのplanは、次のエラーで止まりました。

```
Error: Cycle:
  module.lambda.aws_lambda_function.scan_result (forget)
  module.lambda.aws_lambda_permission.scan_result_from_eventbridge (destroy deposed ...)
  module.lambda.aws_lambda_permission.scan_result_from_eventbridge
```

原因は、古い許可がstateの上でscan-resultの関数に依存していたことです（古い設定では、許可の`function_name`が関数のリソースを参照していた）。

- 依存があるので、Terraformは「古い許可を消す」を「関数を管理から外す」より前に置きます。
- `create_before_destroy`を付けると、「新しい許可を作る」を「古い許可を消す」より前に置きます。
- この2つの順番に、`create_before_destroy`が依存先（ここでは関数）の扱いに加える順番が組み合わさり、エラーに出た3つの処理が互いの終わりを待つ形になりました。`create_before_destroy`を外すとplanが通ったので、循環の元はこの組み合わせです。Terraformが依存先のforgetをどの順に置くかの細かい規則までは、確かめていません。

`terraform validate`は、stateを読まないので、このエラーを出しません。stgのstateでplanを作って初めて分かりました。

`create_before_destroy`を外して直しました（#344）。既定の順番では、古い許可を消し、関数を管理から外し、新しい許可を作ります。新しい許可は関数のリソースを参照しない（名前の文字列と`qualifier`で指す）ので、関数を外す処理を待つ必要がなく、循環しません。代わりに、古い許可を消してから新しい許可ができるまでの数秒、EventBridgeはscan-resultを呼べません。添付やプロフィール画像を送っていないときにapplyして避けます。新しい環境では古い許可がないので、この置き換えは起きません。
