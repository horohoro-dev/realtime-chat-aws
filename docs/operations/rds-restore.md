# prd の RDS の復元

作成日：2026-12-06

prd の RDS（`rc-db-prd`）を、AWS Backup の復旧ポイントから復元する手順です。まず別の名前のインスタンスに復元してデータを確かめ、そのあとアプリの接続先を切り替えるか、復元したインスタンスを消して元に戻します。

バックアップの方針は、[構成の全体像](../design/architecture.md)の 3.6 にあります。

> HCP Terraform が使えない間（[ADR-0010](../adr/0010-terraform-local-s3-backend.md)）は、この手順の HCP Terraform の操作を、[Terraform を手元から動かす手順](terraform-local.md)の操作に読み替えます。state の版を控えて戻す操作は、S3 のバケットのバージョンで行います（手元から動かす手順の 4.4）。

## 1. バックアップの設定

| 項目 | 値 |
|---|---|
| ボールト | `rc-prd`（AWS 管理のキー `aws/backup`） |
| バックアップの計画 | `rc-prd`、ルール `daily` |
| 対象 | `rc-db-prd` |
| 時刻 | 毎日 19:00（日本時間）に始め、60 分以内に始まらなければ失敗、120 分以内に終える |
| 残す日数 | 35 日 |
| ボールトのロック | ガバナンスモード、残す日数は 7〜35 日 |
| サービスロール | `rc-backup-prd`（バックアップと復元の AWS 管理ポリシー） |

コードは `infra/modules/aws/backup` と、`infra/prd/variables.tf` の locals の `backup` にあります。

RDS 自身の自動バックアップ（7 日、毎日 22:00〜22:30）も残しています。7 日以内の、秒単位の時点への復元（ポイントインタイムリカバリ）は、こちらを使います。AWS Backup の復旧ポイントは、1日1つのスナップショットです。

## 2. 復元しても引き継がれないもの

スナップショットには、DB の中身（テーブル、DB の利用者 `rc_admin` と `rc_app`、`rc_app` の `rds_iam` のロール）が入ります。インスタンスの設定の一部と、インスタンスの外にあるものは引き継がれないので、復元のときに指定するか、あとで直します。

| もの | 復元したインスタンスでの扱い |
|---|---|
| インスタンスの ID（DbiResourceId、`db-XXXX`） | 新しい値になる。API のタスクロールの `rds-db:connect` の権限は元の ID を指しているので、そのままでは API は IAM 認証で接続できない |
| マスターパスワードの Secrets Manager での管理 | 復元のときには指定できない（AWS の文書では、復元のときに指定できるのは RDS for Oracle だけ）。パスワードはスナップショットを取ったときの値のままで、元のインスタンスのシークレットは、その後のローテーションで別の値になっていることがある。復元したあとに「Secrets Manager で管理」に変え、新しいシークレットを作らせる |
| IAM データベース認証 | 復元のときに有効にする |
| DB サブネットグループ、セキュリティグループ、パラメータグループ | 指定しないと既定のもの（既定の VPC など）になる。復元のときに元と同じものを選ぶ |
| マルチ AZ、削除保護、拡張モニタリング、Performance Insights | 試すときは、料金を抑えるためにシングル AZ でよい。切り替えるときは、Terraform の apply で元の設定に戻る |
| EventBridge Scheduler の停止と起動 | 対象は `rc-db-prd` という名前のインスタンスだけ。別の名前のインスタンスは夜も止まらないので、試し終えたら消す |

## 3. 復元する

1. AWS Backup → ボールト → `rc-prd` を開き、使う復旧ポイント（リソースが `rc-db-prd`）を選び、「復元」を押す。
2. 次のように入れる。
   - DB インスタンス識別子：`rc-db-prd-restore`
   - DB インスタンスクラス：`db.t4g.micro`
   - マルチ AZ：試すときは「いいえ」
   - DB サブネットグループ：`rc-db-prd`
   - パブリックアクセス：なし
   - VPC セキュリティグループ：`rc-rds-prd` だけ（`default` を外す）
   - DB パラメータグループ：`rc-db-prd`
   - IAM DB 認証：有効
   - 削除保護：無効（試したあとに消すため）
   - 復元のロール：`rc-backup-prd`
3. AWS Backup → ジョブ → 復元ジョブで、状態が「完了」になるまで待つ。かかった時間を 6 章に書く。
4. RDS → データベース → `rc-db-prd-restore` →「変更」で、「AWS Secrets Manager でマスター認証情報を管理」を選び、「すぐに適用」で変更する。新しいシークレット（`rds!db-...`）ができる。

## 4. データを確かめる

RDS はプライベートサブネットにあり、`rc-rds-prd` はマイグレーションのタスクのセキュリティグループ（`rc-db-migrator-prd`）と API のタスクのセキュリティグループからの接続だけを受けます。CloudShell を VPC の中で動かし、マイグレーションのタスクと同じセキュリティグループを付けて接続します。

CloudShell は、psql を入れるときと Secrets Manager を呼ぶときに、NAT インスタンスを通ってインターネットに出ます。NAT インスタンスは、EventBridge Scheduler で毎日 3:00 に止まり、11:30 に起動します。

1. EC2 → インスタンスで、`rc-nat-1a-prd` と `rc-nat-1c-prd` の状態を確かめる。止まっていれば両方を起動し、「実行中」になるまで待つ。
2. CloudShell →「アクション」→「VPC 環境を作成」で、次のように作る。
   - VPC：`realtime-chat-prd`
   - サブネット：`private-subnet-1a-prd` か `private-subnet-1c-prd`
   - セキュリティグループ：`rc-db-migrator-prd`（外へは HTTPS と、RDS への 5432 だけを許している）
3. psql を入れる。

   ```bash
   sudo dnf install -y postgresql17
   ```

4. 3章の手順 4 でできたシークレットからパスワードを読み、接続する。`<シークレットの ARN>` は、RDS の画面の「設定」タブの「マスター認証情報 ARN」。

   ```bash
   export PGPASSWORD=$(aws secretsmanager get-secret-value --secret-id '<シークレットの ARN>' --query SecretString --output text | jq -r .password)
   ```

   ```bash
   psql "host=<rc-db-prd-restore のエンドポイント> port=5432 dbname=realtime_chat user=rc_admin sslmode=verify-full sslrootcert=system"
   ```

   `sslrootcert=system` で証明書の確認に失敗するときは、RDS の CA の証明書（`global-bundle.pem`）を取得し、そのパスを `sslrootcert` に渡す。

5. 次のことを確かめる。

   ```sql
   SELECT count(*) FROM accounts_user;
   ```

   ```sql
   SELECT count(*), max(created_at) FROM rooms_message;
   ```

   ```sql
   SELECT rolname FROM pg_roles WHERE pg_has_role('rc_app', oid, 'member');
   ```

   - 利用者とメッセージの数が 0 でない
   - メッセージの `created_at` の最大が、復旧ポイントを作った時刻より前で、その時刻に近い
   - 3つ目に `rds_iam` が出る（`rc_app` が IAM 認証で接続できる）

6. 終わったら `\q` で抜け、CloudShell の VPC 環境を消す。

## 5. 切り替えるか、元に戻す

### 5.1 元に戻す（試しただけのとき）

1. RDS → データベース → `rc-db-prd-restore` →「アクション」→「削除」。最終スナップショットは作らない。自動バックアップも残さない。
2. 3章の手順 4 で RDS が作ったシークレット（`rds!db-...`）は、インスタンスを消すと RDS が消す。Secrets Manager の画面で、消える予定になっていることを確かめる。

`rc-db-prd` とアプリには何も変えていないので、ほかに戻すものはありません。

### 5.2 アプリの接続先を切り替える（元の DB が使えないとき）

この手順はまだ試していません。試すときは、手順と結果を 6 章に足してください。

アプリは、Parameter Store の `/realtime-chat/prd/ecspresso/db-host`（Terraform の `module.rds` の値）から接続先を読みます。復元したインスタンスの名前を `rc-db-prd` に変えれば、エンドポイントのホスト名は元と同じになります。

#### 準備（書き込みを止める前）

1. 3章と4章のとおりに `rc-db-prd-restore` に復元し、データを確かめておく。
2. 4章のとおり CloudShell から `rc-db-prd-restore` に接続し、Django のセッション（`django_session` テーブル）をすべて消す。全員がログインし直すことになる。

   ```sql
   DELETE FROM django_session;
   ```

   - スナップショットには、スナップショットを取った後にログアウトしたセッションも入っている。消さないと、期限内なら使えるようになる
   - `rc-db-prd-restore` は、書き込みを戻すまでアプリから使われないので、ここで消せば新しいセッションは混ざらない
3. 手順 10 の `import` ブロックを足す PR を作っておく（まだマージしない）。
4. HCP Terraform の prd のワークスペースの「States」で、今の state の版を控える。途中でやめるときに、この版に戻す。

#### 書き込みを止める

API のタスクが1つも動いていなければ、DB に書き込むものはありません。ALB は 503 を返し、CloudFront がメンテナンスのページを出します。メンテナンスのページは、API が 502〜504 を返したときにだけ出るので、それだけでは書き込みは止まりません。

API のタスクとマイグレーションのタスクを起動するのは、スケジュールと deploy-prd です。どちらも止めます。

5. EventBridge → スケジューラー → スケジュールで、グループ `rc-prd` のスケジュール（`ecs-start-*`、`ecs-stop-*`、`rds-start-*`、`rds-stop-*`、EC2 の起動と停止）をすべて無効にする。無効にしないと、作業の途中で 12:00 に API のタスクが起動したり、3:00 に DB や NAT インスタンスが止まったりする。
   - GitHub の Actions で、deploy-prd の実行中の run と、prd の環境の承認を待っている run がないことを確かめる。承認を待っている run は「Reject」する。実行中の run は終わるのを待つ
   - 手順 12 まで、deploy-prd を動かさず、承認もしない。作業していることを、承認できる人に伝えておく
6. ECS → クラスター `rc-prd` → サービス `rc-api-prd` を「更新」し、タスクの数を 0 にする。サービスの画面で、実行中のタスクが 0 になるまで待つ。

#### 名前を入れ替える

名前を変えるのに、削除保護を外す必要はありません。削除保護は有効のままにします。

7. 元のインスタンスの名前を `rc-db-prd-old` に変える（「すぐに適用」）。状態が「利用可能」に戻るまで待つ。
   - 元のインスタンスの状態が「停止済み」なら、先に「開始」し、「利用可能」になるまで待つ。止まっているインスタンスは、名前を変えられない。起動には数分から数十分かかる
   - 元のインスタンスがもうないときは、この手順を飛ばす。手順 8 と手順 9 は、そのまま進める
8. `rc-db-prd-restore` の名前を `rc-db-prd` に変える（「すぐに適用」）。状態が「利用可能」に戻るまで待つ。
9. Terraform の state は、元のインスタンス（`rc-db-prd-old`）を `module.rds.aws_db_instance.main` として持っている。手元から、prd のワークスペースの state からだけ外す（AWS の DB は消えない）。
   - `removed` ブロックは使えない。`module.rds` の中に同じアドレスの `resource` が残っていると、plan がエラーになる。`resource` を消すには、`module.rds` の出力を使うすべての所（IAM、Parameter Store、バックアップなど）も直す必要がある
   - HCP Terraform の prd のワークスペースの「Runs」で、動いている run と、apply の確認を待っている run がないことを確かめる。あれば、終わるのを待つか、Discard する
   - ワークスペースを画面でロックしない。HCP Terraform では、ワークスペースのロックが state のロックを兼ねる。`state rm` は自分でロックを取り、終わると外すので、先にロックしてあると `state rm` が失敗する
   - 次を動かす

   ```bash
   terraform login
   ```

   ```bash
   terraform -chdir=infra/prd init
   ```

   ```bash
   terraform -chdir=infra/prd state rm 'module.rds.aws_db_instance.main'
   ```

   - ここから手順 11 の apply が終わるまで、ほかの PR を main にマージしない。state に `module.rds.aws_db_instance.main` がない間に別の run を apply すると、DB を新しく作ろうとする

#### Terraform に取り込む

10. 準備の PR（`infra/prd` の `import` ブロック。`to = module.rds.aws_db_instance.main`、`id = "rc-db-prd"`）の plan をやり直し、次の変更が出ることを確かめる。
    - 復元したインスタンスの設定を、コードの値（マルチ AZ、削除保護、拡張モニタリング、Performance Insights）に合わせる
    - API のタスクロールの `rds-db:connect` の権限が、新しい ID（DbiResourceId）を指す
    - マスターのシークレットの ARN が変わり、マイグレーションの実行ロールの権限と Parameter Store の `db-master-user-secret-arn` が新しい ARN を指す
    - 手順 5 で無効にしたスケジュール（`module.eventbridge_scheduler.aws_scheduler_schedule.main`）の `state` が `DISABLED` から `ENABLED` に戻る。Terraform のコードは、スケジュールを有効にしておく形で書いてあるため
    - インスタンスの作り直し（`-/+`）が出ないこと。出たら apply せず、下の「途中でやめるとき」に進む
11. マージして apply する。apply が終わったら、PR で `import` のブロックを消す。
    - apply でスケジュールが有効に戻る。apply が終わったらすぐに、手順 5 と同じにすべて無効にし直す。apply が途中で失敗したときも、すぐに無効にし直す
    - 3:00 と 12:00 の前後には apply しない。apply の途中でスケジュールが動き、API のタスクが起動することがある
    - 無効にし直したら、ECS のサービス `rc-api-prd` の実行中のタスクが 0 であることを確かめる。タスクが起動していたら、手順 6 と同じに 0 に戻す。セッションは手順 2 で消してあるので、古いセッションは使えない

#### 書き込みを戻す

12. deploy-prd を main で動かし、API のタスクを新しいタスク定義（新しいシークレットの ARN）で作り直す。DB への接続の確認が通ることを確かめる。
    - deploy-prd は、ECS のサービスを更新してから、API のロールで DB に接続できるかを確かめる。ALB のヘルスチェックは DB を見ないので、確認より先に利用者のリクエストが API に届く
    - 確認が失敗したら、すぐに手順 6 と同じにタスクの数を 0 に戻し、メンテナンスのページに戻してから原因を調べる。失敗したときに deploy-prd が前のタスク定義に戻しても、そのタスク定義は元の DB で確かめたもので、復元した DB で動く保証はない
    - API のタスクは、ECR からのイメージの取得などで NAT インスタンスを通る。NAT インスタンスが「実行中」であることを確かめておく（4章の手順 1）
13. ログインとメッセージの送信ができることを確かめる。
14. 手順 5 で無効にしたスケジュールを、すべて有効に戻す。
15. `rc-db-prd-old` は、原因を調べ終えてから、削除保護を外して消す。

#### 途中でやめるとき

元のインスタンスに戻せるのは、元のインスタンスがあって、状態が「利用可能」になり、中身が使えるときだけです。元のインスタンスがない、または壊れていて使えないときは戻さず、復元したインスタンスで先に進めます。どちらにするかは、作業する人が決めます。

**元のインスタンスに戻すとき**

戻した後は、手順 5 で無効にしたスケジュールを有効に戻し、API のタスクの数を 2 に戻します。

| 止めた所 | 戻し方 |
|---|---|
| 手順 7 の後 | `rc-db-prd-old` の名前を `rc-db-prd` に戻す |
| 手順 8 の後 | `rc-db-prd`（復元したもの）の名前を `rc-db-prd-restore` に戻し、`rc-db-prd-old` の名前を `rc-db-prd` に戻す |
| 手順 9 の後（apply の前） | 上の手順 8 の後と同じに名前を戻す。HCP Terraform の「States」で、準備の手順 4 で控えた state の版に戻す（「Rollback to this state version」）。スケジュールを有効に戻してから plan を動かし、No changes になることを確かめる |
| 手順 11 の apply の後 | 戻さない。apply の結果を直す PR を出して進める |

**元のインスタンスがない、または使えないとき**

- 名前は戻さない。復元したインスタンスを `rc-db-prd` のまま残す。`rc-db-prd` という名前のインスタンスがなくなると、アプリの接続先がなくなる
- state の版も戻さない。戻した state は元のインスタンスを持っているので、plan がインスタンスを作り直そうとする
- 手順 8 と手順 9 のうち終わっていないものを、先に済ませる。手順 7 の後で止めたときは、どちらも終わっていない
  - 復元したインスタンスの名前が `rc-db-prd-restore` のままなら、手順 8 で `rc-db-prd` に変える
  - `terraform -chdir=infra/prd state list` に `module.rds.aws_db_instance.main` が出るなら、手順 9 で state から外す。残っていると、手順 10 の `import` が、同じアドレスがすでにあるためにエラーになる
- API のタスクは 0 のまま、スケジュールも無効のままにする。手順 10 の plan が通らない原因を直す PR を出し、手順 10 からやり直す
- API のタスクは、手順 12 の deploy-prd で 2 に戻る。deploy-prd は DB への接続を確かめる前にサービスを更新するので、確認が通る前に利用者のリクエストが復元したインスタンスに届く。確認が失敗したら、手順 12 のとおりすぐにタスクの数を 0 に戻す

## 6. 試した結果

試すたびに、表に1行足します。

| 日付 | 復旧ポイントの時刻 | 復元にかかった時間 | 確かめたこと | つまずいた点 |
|---|---|---|---|---|
| | | | | |
