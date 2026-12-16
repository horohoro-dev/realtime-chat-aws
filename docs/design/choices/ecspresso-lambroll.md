# ecspressoとlambrollを使う理由

作成日：2026-12-16

元にした文書：[アプリのデプロイ](../cicd/app-deploy.md)、[ADR-0013](../../adr/0013-lambda-functions-with-lambroll.md)

## 2つの道具が何をするか

- [ecspresso](https://github.com/kayac/ecspresso)は、ECSのタスク定義とサービスを、JSONやYAMLのファイルから作って更新するコマンドです。
- [lambroll](https://github.com/fujiwara/lambroll)は、Lambdaの関数の設定とコードを、JSONのファイル（`function.json`）から作って更新するコマンドです。

このリポジトリでは、AWSのリソースを次のように分けて管理します。

| 管理するもの | 道具 | 設定の場所 |
|---|---|---|
| ECSのタスク定義とサービス | ecspresso | `backend/ecspresso/<タスク>/<env>/` |
| Lambdaの関数（イメージ、設定、版、別名`current`） | lambroll | `backend/ops/<まとまり>/<関数>/lambroll/<env>/function.json` |
| それ以外（VPC、ALB、ロール、ECRのリポジトリ、Parameter Storeの値など） | Terraform | `infra/` |

Terraformは土台を作り、環境ごとの値（サブネット、SG、ロールのARNなど）をParameter Storeに置きます。ecspressoとlambrollはその値を読んで、アプリを配置します。

## 解きたかった問題

アプリの配置には、デプロイのたびに変わる値があります。代表はイメージのタグ（commitのSHA）です。この値をTerraformで持つと、次の問題が起きます。

- イメージのタグをTerraformのコードに書くと、デプロイのたびにTerraformのコードを変えることになります。
- デプロイのワークフローがタグを変え、Terraformのコードが変えない形にすると、次のplanでTerraformがタグを古い値に戻そうとします。
- Lambdaの関数をTerraformで作ると、関数を作る前にECRにイメージが要ります。ECRのリポジトリはTerraformが作るので、新しい環境では「リポジトリだけを先にapplyし、手でイメージを登録してから残りをapplyする」という手作業が挟まります。prdに初めてLambdaを出すときに、実際にこの問題でplanが止まりました（ADR-0013の「起きた問題」）。

## 入れたことで良くなったこと

ecspressoで良くなったこと：

- イメージのタグがTerraformの外に出ました。Terraformのplanがタグを戻そうとすることがなくなりました。
- 夜間に止めるスケジュールがECSのサービスのタスク数を0にしても、Terraformはサービスを持たないので、planがタスク数を戻そうとしません（[構成の全体像](../architecture.md)の4.1）。
- タスク定義（コマンド、ポート、環境変数）をアプリのコードと同じ`backend/`に置けます。コードの変更とタスク定義の変更を1つのPRで確かめられます。
- マイグレーションを`ecspresso run`で1回だけのタスクとして動かし、終わるのを待てます。サービスの更新は`ecspresso deploy`で行い、安定するまで待てます。デプロイの手順（マイグレーション、更新、DBへの接続の確認、失敗したら戻す）をワークフローに素直に書けます（[ADR-0008](../../adr/0008-deploy-db-check-and-rollback.md)）。
- 手元から`ecspresso diff`で設定の差分を見たり、`ecspresso exec`でタスクに入ったりできます。
- デプロイ用のロールにTerraformの権限を付けずに済みます。デプロイのワークフローは、アプリの配置に要る権限だけで動きます。

lambrollで良くなったこと：

- Terraformが関数もイメージも参照しなくなりました。ECRのリポジトリは空のまま作れるので、イメージがなくてもplanとapplyが通ります。
- 「イメージを作る → 関数を作るか更新する」の順番が、デプロイのワークフローの中で閉じます。人がイメージを先に登録する手作業がなくなりました。
- `lambroll deploy`はデプロイのたびに版を発行し、別名`current`を付け替えます。呼び出し側（Step Functions、EventBridge、API）は`current`を呼ぶので、`lambroll rollback`で前の版に戻せます。
- ECSとLambdaで「土台はTerraform、アプリの配置はデプロイのワークフロー」という同じ分け方になりました。

## 引き換えにしたこと

- 新しい環境では、Terraformのapplyを2回します。EventBridgeがLambdaを呼ぶ許可は別名`current`に付けるので、デプロイで別名を作った後でないと作れないためです（ADR-0013）。
- Lambdaのメモリ、タイムアウト、環境変数などが`function.json`に移り、Terraformのplanに出なくなりました。
- ECSのサービスをワークフローの外（コンソールや手元）で変えても、検知する仕組みはありません。サービスを変えるのはデプロイのワークフローだけ、という運用に頼っています。
