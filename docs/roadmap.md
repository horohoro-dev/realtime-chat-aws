# 作業計画

作成日：2026-11-25

## 1. 進め方

大きく4つの段階に分けます。

1. アプリの最小限を作る（Step 0〜1）
2. CI/CD とインフラの土台を作り、AWS で動かす（Step 2〜4）
3. 機能を1つ足すたびにインフラも変える（Step 5〜6）
4. 運用を作り込み、見せる資料を仕上げる（Step 7〜9）

各 Step は「完了条件」を満たしたら次に進みます。完了条件は、README と文書で説明できる形になっているかを基準にしています。

各 Step の期間は決めず、見積もりもしません。

## 2. Step の一覧

| Step | 内容 | インフラの変化 |
|---|---|---|
| 0 | リポジトリの準備 | なし |
| 1 | アプリの最小限（ローカルで動く） | なし（docker compose） |
| 2 | CI | なし（GitHub Actions） |
| 3 | stg 環境の構築と CD | VPC、NAT、ECS、ALB、RDS、CloudFront、S3、Cognito |
| 4 | prd 環境とセキュリティの土台 | マルチ AZ、WAF、バックアップ、監査 |
| 5 | リアルタイム化 | ElastiCache、ALB の WebSocket |
| 6 | 添付ファイル | S3、GuardDuty、EventBridge、Step Functions、Lambda |
| 7 | 監視と通知 | CloudWatch、SNS、Slack |
| 8 | SLO と障害の試験 | AWS FIS |
| 9 | 仕上げ | なし |

## 3. 各 Step の中身

### Step 0：リポジトリの準備

- Makefile、CI、Claude Code の設定を用意します。
- README、CLAUDE.md、INDEX.md を書きます。
- 設計の詳しい仕様と ADR は、使う Step で書きます。

完了条件：`make lint` と `make test` が通る。

### Step 1：アプリの最小限

- Django と Vite の公式の雛形から `backend/` と `frontend/` を作り、lint の設定（Ruff、Biome、TypeScript）を入れます。
- ルームの作成と一覧、メンバーの招待、ルームの中でのメッセージの送受信（数秒ごとのポーリング）
- ローカルでは仮のログイン（Django の管理用ユーザー）で済ませます
- 画面は3つ：ルームの一覧、ルームの作成、チャット
- 作り込まないこと：画面の装飾、検索、既読、通知、編集と削除

完了条件：ローカルで2つのブラウザから同じルームにメッセージを送り合える。テストがある。

### Step 2：CI

- lint、型検査、テスト、ビルドを Matrix で並列に動かす
- Trivy と Dependabot の脆弱性検査。結果を Actions の Artifact に残す
- コンテナイメージのビルドの検査

完了条件：PR を出すと全検査が動き、必須チェックが通らないとマージできない。

### Step 3：stg 環境と CD

- AWS Organizations と5つのアカウント、SCP、IAM Identity Center、組織の CloudTrail
- Terraform の土台（HCP Terraform のワークスペース、HCP Terraform の OIDC の IAM ロール）
- VPC、NAT インスタンス、ECS on Fargate、ALB、RDS、CloudFront と S3（画面の配信）、Cognito、Route 53 と ACM
- CD：develop 向けの PR で stg の terraform plan、develop へのマージで stg の plan、承認、apply（[Terraform の CI/CD](design/cicd/terraform.md)）
- 夜間と休日の停止

完了条件：stg のドメインで Cognito でログインし、チャットができる。インフラの変更が PR から plan と apply まで流れる。

### Step 4：prd 環境とセキュリティの土台

- prd 環境。同じモジュールを設定値だけ変えて使う
- マルチ AZ（ECS、NAT インスタンス。RDS をマルチ AZ にするかは Step 4 の前に決める）
- WAF、AWS Backup、CloudTrail、GuardDuty、Security Hub
- CD：main 向けの PR で prd の terraform plan、main へのマージで prd の plan、承認、apply（[Terraform の CI/CD](design/cicd/terraform.md)）

完了条件：prd で動く。バックアップから復元を1回試し、手順を Runbook に書いた。

### Step 5：リアルタイム化

- Django Channels と WebSocket。ポーリングをやめる
- ElastiCache（Valkey）。ECS のタスクが2つ以上でもメッセージが届く
- ElastiCache は Serverless にし、夜間と休日も動かしたままにする（[ADR-0007](adr/0007-websocket-elasticache-serverless.md)）

完了条件：prd で、別々のタスクにつながった2人の間でメッセージが即時に届く。

### Step 6：添付ファイル

- ブラウザから S3 への直接のアップロード（署名付き URL）
- GuardDuty のマルウェア検査
- Step Functions：ファイルの種類で分岐し、複数ファイルを並列に処理し、失敗したら再試行と通知
- Lambda：画像の縮小、動画の1コマの切り出し、PDF の1ページ目の画像化
- ECS のタスク：動画の圧縮
- 画面にサムネイルを表示
- ADR：Step Functions を選んだ理由

完了条件：画像、動画、PDF を同時に添付でき、サムネイルが表示される。わざと壊れたファイルを送ると Slack に通知が来る。

### Step 7：監視と通知

- CloudWatch のダッシュボード、アラーム、ログ
- SNS → Slack
- 分散トレース（X-Ray など。要検討）

完了条件：アラームの一覧と、各アラームが鳴ったときの対応が Runbook にある。

### Step 8：SLO と障害の試験

- SLO と、その根拠を決める
- AWS FIS で ECS のタスクの停止と AZ の障害を再現する
- ポストモーテムと Runbook を書く

完了条件：障害を2件以上起こし、検知、対応、振り返りの記録が残っている。

### Step 9：仕上げ

- 構成図（画像）、README、月額の費用、今後の課題

完了条件：README を1分読めば、何を、なぜ、どう作ったかが分かる。

## 4. 保留している作業

次の作業は、Step 6 に進むときに残したものです。Step 6 以降の作業は、これらを前提にしません。

| 作業 | Step | 保留の理由 | 再開する条件 |
|---|---|---|---|
| 組織の CloudTrail、GuardDuty、Security Hub（#167） | 3、4 | security と log-archive のアカウントを作れない。組織のアカウントの数が上限に達している（閉鎖した dev のアカウントも、閉鎖から90日は数に入る）。上限の引き上げの申請は、まだ返事がない | 申請が通る、閉鎖した dev のアカウントが数から外れる、または使っていない identity のアカウントを security と log-archive を兼ねるアカウントにすると決める |
| バックアップからの復元の試験（#166） | 4 | 最初のバックアップがまだできていない（毎日 19:00 に始まる） | バックアップが1つできたら、`docs/operations/rds-restore.md` の手順で人が試し、結果を書く |
| WAF の sqli のルールを「止める」に変える（#196） | 4 | stg で数日使い、WAF のログ（`aws-waf-logs-rc-stg`）に普通のメッセージの誤検知がないかを見てから決める | ログを見て、誤検知がないと確かめる |
| WAF の rate-limit の根拠を直す | 4 | `infra/stg/variables.tf` と `infra/prd/variables.tf` のコメントが、画面が3秒ごとにメッセージを取り直す前提のまま。Step 5 でポーリングをやめた。上限の値を見直す判断が要る | #196 と一緒に WAF を見直すとき |
| デプロイの後の WebSocket のつなぎ直しの確認 | 5 | Step 5 の完了条件には入らない。画面を開いたままデプロイする機会を待つ | 次に deploy-stg か deploy-prd を動かすとき |

### HashiCorp の CI の侵害で止めている作業

2026-12-05 に HashiCorp の CI が侵害され、リリースの署名鍵と Terraform Registry の同期のトークンが流出した疑いがあります（[HCSEC-2026-64](https://discuss.hashicorp.com/t/hcsec-2026-64-security-update-regarding-hashicorp-ci-systems/78844)）。盗まれた鍵で正規の署名を付けた、改ざんされた新しいリリースが出るおそれがあります。

HCP Terraform で plan と apply を動かす作業は、次の条件を満たすまで止めます。Terraform を動かさない作業（アプリ、文書、コンソールでの作業）は止めません。

- 再開する条件：HashiCorp が、調査と署名の資格情報の入れ替えを終えたと公式に発表する
- 再開するときに決めること：Terraform と provider を、今の版のままにするか、新しい版を公式の告知と照らして確かめてから上げるか
- 今の版は、どれも 2026-12-05 より前に公開されたものです。`hashicorp/aws` 6.44.0 と `hashicorp/random` 3.8.1 は `.terraform.lock.hcl` で、Terraform 1.17.2 は `infra/.terraform-version`、`mise.toml`、HCP Terraform のワークスペースの設定で固定しています

2026-12-09 には、HCP Terraform の環境への不正アクセスが確認され、HCP Terraform が全面停止しました。再開を待たずに作業を進めるため、state を S3 に移し、plan と apply を手元から動かすことにしました（[ADR-0010](adr/0010-terraform-local-s3-backend.md)、#275）。下の表の作業は、#275 で stg と prd の import を終えた後に、手元からの apply で再開します。Terraform と provider は、上の今の版のまま使います。

| 作業 | Step | 止める理由 |
|---|---|---|
| develop から main への反映 | 6 | develop には、Terraform を変える #225、#228、#235、#239、#242、#251 がマージ済み。main にマージすると、HCP Terraform で prd の plan と apply が動く |
| 添付の処理のステートマシンを Terraform に取り込む（#241） | 6 | stg で apply する |
| 添付の処理の失敗を Slack に通知する（#229） | 6 | stg で apply する |
| stg で添付ファイルの流れを確かめ、prd に広げる（#230） | 6 | #229 と #241 に依存し、prd でも apply する |
| 上の表の #167、#196（sqli のルールを「止める」に変えるところ）、WAF の rate-limit | 3、4 | どれも apply する。上の表の再開する条件を満たしても、この問題が解決するまで待つ |
| 監視と通知（CloudWatch、SNS、Slack） | 7 | apply する |
| AWS FIS の試験のテンプレート | 8 | Terraform で作るなら apply する |
| Dependabot に Terraform の provider を足す | なし | 新しい版を上げる PR が届くようになる。新しい版を確かめられるようになってから足す |

## 5. 余力があればやること

- プロフィールのアイコン画像（Step 6 の仕組みを使う）
