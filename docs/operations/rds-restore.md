# prd の RDS の復元

作成日：2026-12-06

prd の RDS（`rc-db-prd`）を、AWS Backup の復旧ポイントから復元する手順です。まず別の名前のインスタンスに復元してデータを確かめ、そのあとアプリの接続先を切り替えるか、復元したインスタンスを消して元に戻します。

バックアップの方針は、[構成の全体像](../design/architecture.md)の 3.6 にあります。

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

1. CloudShell →「アクション」→「VPC 環境を作成」で、次のように作る。
   - VPC：`realtime-chat-prd`
   - サブネット：`private-subnet-1a-prd` か `private-subnet-1c-prd`
   - セキュリティグループ：`rc-db-migrator-prd`（外へは HTTPS と、RDS への 5432 だけを許している）
2. psql を入れる。

   ```bash
   sudo dnf install -y postgresql17
   ```

3. 3章の手順 4 でできたシークレットからパスワードを読み、接続する。`<シークレットの ARN>` は、RDS の画面の「設定」タブの「マスター認証情報 ARN」。

   ```bash
   export PGPASSWORD=$(aws secretsmanager get-secret-value --secret-id '<シークレットの ARN>' --query SecretString --output text | jq -r .password)
   ```

   ```bash
   psql "host=<rc-db-prd-restore のエンドポイント> port=5432 dbname=realtime_chat user=rc_admin sslmode=verify-full sslrootcert=system"
   ```

   `sslrootcert=system` で証明書の確認に失敗するときは、RDS の CA の証明書（`global-bundle.pem`）を取得し、そのパスを `sslrootcert` に渡す。

4. 次のことを確かめる。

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

5. 終わったら `\q` で抜け、CloudShell の VPC 環境を消す。

## 5. 切り替えるか、元に戻す

### 5.1 元に戻す（試しただけのとき）

1. RDS → データベース → `rc-db-prd-restore` →「アクション」→「削除」。最終スナップショットは作らない。自動バックアップも残さない。
2. 3章の手順 4 で RDS が作ったシークレット（`rds!db-...`）は、インスタンスを消すと RDS が消す。Secrets Manager の画面で、消える予定になっていることを確かめる。

`rc-db-prd` とアプリには何も変えていないので、ほかに戻すものはありません。

### 5.2 アプリの接続先を切り替える（元の DB が使えないとき）

この手順はまだ試していません。試すときは、手順と結果を 6 章に足してください。

アプリは、Parameter Store の `/realtime-chat/prd/ecspresso/db-host`（Terraform の `module.rds` の値）から接続先を読みます。復元したインスタンスの名前を `rc-db-prd` に変えれば、エンドポイントのホスト名は元と同じになります。

1. メンテナンスのページを出すか、API のタスク数を 0 にして、書き込みを止める。
2. 元のインスタンスの削除保護を外し、名前を `rc-db-prd-old` に変える（「すぐに適用」）。
3. `rc-db-prd-restore` の名前を `rc-db-prd` に変える（「すぐに適用」）。
4. Terraform の state は、元のインスタンス（`rc-db-prd-old`）を `module.rds.aws_db_instance.main` として持っている。手元から、prd のワークスペースの state からだけ外す（AWS の DB は消えない）。
   - `removed` ブロックは使えない。`module.rds` の中に同じアドレスの `resource` が残っていると、plan がエラーになる。`resource` を消すには、`module.rds` の出力を使うすべての所（IAM、Parameter Store、バックアップなど）も直す必要がある
   - HCP Terraform のワークスペースの画面で、ワークスペースをロックしてから、次を動かす

   ```bash
   terraform login
   ```

   ```bash
   terraform -chdir=infra/prd init
   ```

   ```bash
   terraform -chdir=infra/prd state rm 'module.rds.aws_db_instance.main'
   ```

   - 終わったら、ワークスペースのロックを外す
5. PR で、`infra/prd` に `import` ブロック（`to = module.rds.aws_db_instance.main`、`id = "rc-db-prd"`）を足し、復元したインスタンスを取り込む。HCP Terraform の plan で、次の変更が出ることを確かめる。
   - 復元したインスタンスの設定を、コードの値（マルチ AZ、削除保護、拡張モニタリング、Performance Insights）に合わせる
   - API のタスクロールの `rds-db:connect` の権限が、新しい ID（DbiResourceId）を指す
   - マスターのシークレットの ARN が変わり、マイグレーションの実行ロールの権限と Parameter Store の `db-master-user-secret-arn` が新しい ARN を指す
   - インスタンスの作り直し（`-/+`）が出ないこと。出たら apply しない
6. マージして apply する。apply が終わったら、PR で `import` のブロックを消す。
7. deploy-prd を main で動かし、API のタスクを新しいタスク定義（新しいシークレットの ARN）で作り直す。DB への接続の確認が通ることを確かめる。
8. 書き込みを戻し、ログインとメッセージの送信ができることを確かめる。
9. `rc-db-prd-old` は、原因を調べ終えてから消す。

## 6. 試した結果

試すたびに、表に1行足します。

| 日付 | 復旧ポイントの時刻 | 復元にかかった時間 | 確かめたこと | つまずいた点 |
|---|---|---|---|---|
| | | | | |
