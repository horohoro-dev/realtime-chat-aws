# CI/CDのワークフローと、関係のある変更のときだけ動かす工夫

作成日：2026-12-16

元にした文書：[アプリのデプロイ](../cicd/app-deploy.md)、[TerraformのCI/CD](../cicd/terraform.md)、`.github/workflows/`、`.github/actions/`、`.github/scripts/`

CI/CDはGitHub Actionsで動かします。ワークフローは`.github/workflows/`の8つです。どのワークフローも、変更のあったファイルを見て、要る仕事だけをします。仕組みは3段あり、それぞれ「ワークフローを動かすか」「ジョブを動かすか」「デプロイの手順を動かすか」を決めます。TerraformのplanとapplyはGitHub Actionsでは動かさず、手元から動かします（[ADR-0010](../../adr/0010-terraform-local-s3-backend.md)）。

## ワークフローの一覧

| ワークフロー | 動くとき | すること |
|---|---|---|
| `ci.yml` | PRを作ったときと、PRにpushしたとき | lint、型検査、テスト、イメージのビルドと検査、Trivy（脆弱性、秘密の値、設定ミスの検査）。変更のあった側のジョブだけを動かす |
| `pinact.yaml` | ワークフローか`.pinact.yaml`を変えたPRと、そのdevelopとmainへのpush | アクションがcommitのSHAで固定され、版のコメントがそのSHAと合っているかを確かめる |
| `deploy-stg.yml` | developへのpushで、`backend/`、`frontend/`、このワークフロー、`.github/actions/`、`.github/scripts/`のどれかが変わったとき | バックエンドをstgのECSに、画面をstgのS3とCloudFrontにデプロイする |
| `deploy-prd.yml` | mainへのpushで、`deploy-stg.yml`と同じ範囲が変わったとき | stgで確かめたイメージをprdに写してデプロイする。人の承認の後に動く |
| `deploy-step-functions-stg.yml` | developへのpushで、`backend/ops/step-functions/`かこのワークフローが変わったとき | 添付の処理のLambdaの関数を、stgでビルドして更新する |
| `deploy-step-functions-prd.yml` | mainへのpushで、`backend/ops/step-functions/`かこのワークフローが変わったとき | stgの関数のイメージをprdに写して更新する。人の承認の後に動く |
| `deploy-avatar-stg.yml` | developへのpushで、`backend/ops/avatar/`かこのワークフローが変わったとき | プロフィール画像のLambdaの関数を、stgでビルドして更新する |
| `deploy-avatar-prd.yml` | mainへのpushで、`backend/ops/avatar/`かこのワークフローが変わったとき | stgの関数のイメージをprdに写して更新する。人の承認の後に動く |

どのデプロイのワークフローも、Actionsの画面から手で動かせます（Run workflow）。手で動かしたときは、下の3段の判定をせず、すべてを配置します。

### ci.ymlのジョブ

| ジョブ | 動くとき | すること |
|---|---|---|
| `changes` | 毎回 | 変更のあった側を判定する（下の「2段目」） |
| `backend-lint` | backendが変わったとき | ruffのlintと整形の確認 |
| `backend-test` | backendが変わったとき | PostgreSQLのサービスコンテナを立ててpytestを動かす |
| `backend-schema` | backendが変わったとき | コードから作り直した`api/openapi.yaml`が、commitされたものと同じかを確かめる |
| `backend-image` | backendが変わったとき | イメージをビルドし、Trivyで検査し、起動して`GET /api/me/`が403を返すかを確かめる。pushはしない |
| `step-functions` | 添付の処理のLambdaが変わったとき | 関数ごとにlint、テスト、イメージのビルドを確かめる |
| `avatar` | プロフィール画像のLambdaが変わったとき | 同上 |
| `frontend` | frontendが変わったとき | lint、型検査、テスト、ビルドを並列に動かす |
| `e2e` | backendかfrontendが変わったとき | PostgreSQLとValkeyのサービスコンテナを立て、PlaywrightでE2Eのテストを動かす |
| `security-scan` | 毎回 | リポジトリ全体をTrivyで検査する |
| `infra-lint` | infraが変わったとき | `terraform fmt`とtflintを動かす（`make lint-infra`）。AWSには接続しない |
| `ci-result` | 毎回（ほかのジョブがすべて終わった後） | ほかのジョブに失敗か取り消しがあれば失敗にする |

### デプロイのワークフローの流れ

- `deploy-stg.yml`：`backend`のジョブがイメージをビルドしてECRにpushし、ecspressoでマイグレーション、サービスの更新、DBへの接続の確認をします。その後、`frontend`、`frontend-build`、`frontend-publish`のジョブが画面をビルドしてS3に置き、CloudFrontのキャッシュを消します。画面は`backend`が成功したときだけ置くので、新しい画面がまだ配置されていないAPIを呼ぶことはありません。
- `deploy-prd.yml`：stgでDBへの接続を確かめたイメージを、同じダイジェストのままprdのECRに写し、stgと同じ手順でデプロイします。mainからイメージを作り直しません。
- Lambdaのワークフロー：`changes`のジョブが更新する関数を決め、更新のジョブを関数ごとのmatrixで動かします。stgはイメージをビルドし、prdはstgのイメージを写してから、lambrollで関数を更新します。

詳しい手順は[アプリのデプロイ](../cicd/app-deploy.md)の3、7、8にあります。

## 関係のある変更のときだけ動かす仕組み

判定は3段です。

| 段 | 決めること | 仕組み | 使うワークフロー |
|---|---|---|---|
| 1段目 | ワークフローを動かすか | `on`の`paths`（GitHub Actionsの機能） | デプロイのワークフローと`pinact.yaml` |
| 2段目 | ジョブを動かすか | `changes`のジョブがパスで判定し、各ジョブの`if`で使う | `ci.yml` |
| 3段目 | デプロイの手順を動かすか | 前に配置し終えたcommitとの差分をスクリプトで見る | デプロイのワークフロー |

### 1段目：ワークフローの`paths`

`on.push.paths`か`on.pull_request.paths`に書いたパスが変わったときだけ、GitHubがワークフローを始めます。たとえば`deploy-step-functions-stg.yml`は、次のように書きます。

```yaml
on:
  push:
    branches: [develop]
    paths:
      - "backend/ops/step-functions/**"
      - ".github/workflows/deploy-step-functions-stg.yml"
```

`backend/ops/avatar/`だけを変えたpushでは、このワークフローは始まりません。ワークフロー自身のファイルも`paths`に入れるので、ワークフローを直したときも動いて確かめられます。

1段目はおおまかに絞るだけです。`deploy-stg.yml`の`paths`は`backend/**`なので、`backend/tests/`だけを変えたpushでも始まります。細かい判定は3段目で行います。

### 2段目：ci.ymlのchangesのジョブ

`ci.yml`はワークフローの`paths`を使わず、PRのたびに必ず動きます。最初の`changes`のジョブが、[dorny/paths-filter](https://github.com/dorny/paths-filter)（PRで変わったファイルをパターンで分類するアクション）で、変更を5つに分けます。

| 出力 | 対象のパス |
|---|---|
| `backend` | `backend/**`、`api/openapi.yaml`、`docker-compose.yml`、`.github/workflows/ci.yml`、`.github/scripts/**` |
| `frontend` | `frontend/**`、`api/openapi.yaml`、`.github/workflows/ci.yml` |
| `step-functions` | `backend/ops/step-functions/**`、`backend/pyproject.toml`、`mk/**`、`.github/workflows/ci.yml` |
| `avatar` | `backend/ops/avatar/**`、`backend/pyproject.toml`、`mk/**`、`.github/workflows/ci.yml` |
| `infra` | `infra/**`、`Makefile`、`mise.toml`、`.github/workflows/ci.yml` |

各ジョブは`needs: changes`で`changes`の後に動き、`if`で出力を見ます。

```yaml
backend-test:
  needs: changes
  if: needs.changes.outputs.backend == 'true'
```

`if`が偽のジョブは動かず、結果が「skipped」になります。

- `api/openapi.yaml`はバックエンドとフロントエンドの両方の出力に入れます。APIの定義が変わると、両方の検査が要るためです。
- `ci.yml`自身は、すべての出力に入れます。CIを直したときに、すべてのジョブが動きます。
- `security-scan`には`if`を付けず、毎回動かします。秘密の値はどのファイルにも入りうるためです。

**ci-resultで必須チェックを1つにする理由**

mainとdevelopのブランチ保護では、`ci-result`だけを必須チェックにしています。

- ワークフローの`paths`で動かなかったワークフローのチェックは、結果が出ません。そのチェックを必須にすると、PRがマージできなくなります。2段目でジョブを飛ばす形にしたのは、ワークフロー自体は毎回動かして、`ci-result`の結果を必ず出すためです。
- 飛ばしたジョブは「skipped」で、失敗ではありません。`ci-result`は`if: always()`でほかのジョブの後に必ず動き、ほかのジョブの結果に「failure」か「cancelled」があるときだけ失敗します。
- 必須チェックを`backend-test`などジョブごとにすると、ジョブを足したり名前を変えたりするたびに、ブランチ保護の設定も変えることになります。`ci-result`に集めれば、ブランチ保護は変えずに済みます。

### 3段目：前に配置し終えたcommitとの差分

デプロイのワークフローは、ワークフローが始まった後に、もう一度変更を見て、デプロイの手順を動かすかを決めます。比べる相手は**前に配置し終えたcommit**です。直前のpushの前のcommit（`github.event.before`）とは比べません。

**直前のpushと比べない理由**

デプロイのワークフローは`concurrency`で1つずつ順に動きます。前のrunを待っているrunは1つだけで、さらに後から来たrunに置き換えられます。

1. `backend/`だけを変えたpush Aのrunが、前のrunを待っています。
2. その間に、`frontend/`だけを変えたpush Bが来ます。Aのrunは置き換えられ、動きません。
3. Bのrunが直前のpush（A）との差分だけを見ると、`frontend/`の変更しか見えません。Aの`backend/`の変更は配置されずに残ります。

前に配置し終えたcommitと比べれば、置き換えられたrunの変更も差分に入るので、配置し損ねません。

**配置し終えたcommitの置き場所**

「前に配置し終えたcommit」は、配置したものごとに次の場所から読みます。

| 配置するもの | 読む場所 | 判定するスクリプト |
|---|---|---|
| バックエンド（ECS） | ECSのサービスが動かしているイメージのタグ（commitのSHAの先頭12文字） | `.github/actions/backend-plan/plan.sh` |
| 画面（S3） | Parameter Storeの`/realtime-chat/<env>/frontend/deployed-commit`（配置の後にワークフローが書く） | `.github/actions/frontend-plan/plan.sh` |
| Lambdaの関数 | 関数の別名`current`が指すイメージのタグ`deployed-<commit>` | `.github/scripts/changed-functions.sh` |

バックエンドとLambdaは、AWSで今動いているもののタグから読みます。デプロイが失敗した関数や、取り消されたrunで配置されなかった関数も、動いている版と比べるので、次のrunで更新されます。

**差分の見方**

スクリプトは`git diff --quiet <配置し終えた commit> HEAD -- <見るパス>`で、見るパスに変更があるかを調べます。そのため、デプロイのジョブはcheckoutで`fetch-depth: 0`を指定し、履歴をすべて取ります。

バックエンドは、見るパスを2つに分けて、手順ごとに動かすかを決めます。

| 見るパス | 中身 | 変わっていないとき |
|---|---|---|
| イメージに入るファイル | `backend/Dockerfile`、`backend/apps`、`backend/config`、`backend/pyproject.toml`、`backend/uv.lock`、APIのecspressoの定義など | デプロイを省く |
| DBに関わるファイル | マイグレーション、`backend/apps/database`、`backend/config/settings`、依存のファイル、マイグレーションのecspressoの定義 | マイグレーションを省く |

たとえば`backend/tests/`だけを変えたpushは、1段目では`backend/**`に当たってワークフローが始まります。3段目ではどちらのパスにも当たらないので、デプロイを省いて成功で終わります。

**全部を動かすとき**

次のときは、差分を見ずにすべての手順を動かします。確かめられないときは配置する側に倒す、という決まりです。

- 手で動かした（`workflow_dispatch`）
- 配置し終えたcommitが分からない（サービスや関数がまだない、Parameter Storeに値がない、タグが`deployed-`で始まらない）
- そのcommitがgitの履歴にない、または今のcommitの祖先でない
- 前の配置が途中で止まった（画面の`deployed-commit`が`deploying`のまま、バックエンドのサービスのタスク定義がDBへの接続を確かめたものと違う）

### そのほかの省き方

- **同じイメージを作り直さない**：イメージのタグはcommitのSHAで、ECRのタグは書き換えられない設定です。同じタグのイメージがECRにあれば、ビルドとpushを省きます。
- **ビルドのレイヤーを使い回す**：ビルドのレイヤーをGitHub Actionsのキャッシュに置きます。依存が変わらなければ、依存を入れる層を作り直しません。バックエンドのキャッシュは週ごとに分け、週に1回はDebianの更新を入れ直します。Lambdaのキャッシュは関数ごとに分け、`ci.yml`とstgのデプロイで同じものを使います。
- **prdではビルドしない**：prdのデプロイはstgのイメージを写すだけです。
- **ci.ymlの古いrunを止める**：`ci.yml`は`concurrency`の`cancel-in-progress: true`で、同じPRに新しいpushが来たら古いrunを止めます。デプロイのワークフローは途中で止めるとマイグレーションだけが進んだ状態になりうるので、止めずに順に動かします。

## この仕組みで良くなること

- 変更と関係のないジョブとデプロイが動かないので、CIの待ち時間とGitHub Actionsの実行時間が減ります。文書だけのPRでは、`changes`、`security-scan`、`ci-result`の3つだけが動きます。
- 関係のないデプロイを動かさないので、stgとprdのサービスを不要に入れ替えません。タスクの入れ替えで切れるWebSocketの接続も減ります。
- 3段目は配置し終えたcommitと比べるので、runが置き換えられても、デプロイが失敗しても、変更を配置し損ねません。
- ブランチ保護の必須チェックは`ci-result`の1つで済み、ジョブを足しても設定を変えずに済みます。

## 引き換えにしたこと

- **見るパスの一覧を手で保つ必要があります。** パスの一覧は、`ci.yml`の`changes`、デプロイのワークフローの`paths`、`backend-plan/plan.sh`の`image_paths`と`db_paths`、`changed-functions.sh`の引数に分かれています。たとえば`backend/Dockerfile`が新しいフォルダをCOPYするようにしたのに`image_paths`に足し忘れると、そのフォルダだけを変えたpushはデプロイされません。一覧が正しいことを自動で確かめる仕組みはありません。
- **飛ばしたジョブは何も確かめません。** 文書だけのPRでは、テストのジョブが動きません。パスの分け方を誤ると、壊れた変更が検査を通ります。
- **判定のスクリプトが増えます。** 3段目の判定（`plan.sh`、`changed-functions.sh`）は、それぞれ数十行のシェルのスクリプトです。前の配置が途中で止まったときなどの分岐を含みます。
- **デプロイのジョブは履歴をすべて取ります。** 差分を見るために`fetch-depth: 0`を指定するので、checkoutに少し時間がかかります。
- **デプロイの判定にはAWSの権限が要ります。** 動いているイメージのタグやParameter Storeの値を読むので、判定の段階でデプロイ用のロールを引き受けます。
