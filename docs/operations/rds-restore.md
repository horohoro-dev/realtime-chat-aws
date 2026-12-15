# prdのRDSの復元

作成日：2026-12-06

prdのRDS（`rc-db-prd`）を、AWS Backupの復旧ポイントから復元する手順です。まず別の名前のインスタンスに復元してデータを確かめ、そのあとアプリの接続先を切り替えるか、復元したインスタンスを消して元に戻します。

バックアップの方針は[構成の全体像](../design/architecture.md)の3.6にあります。

> Terraformのplanとapplyは[Terraformを手元から動かす手順](terraform-local.md)に沿って手元から動かします。stateの版を控えて戻す操作はS3のバケットのバージョンで行います（手元から動かす手順の4.4）。

## 1. バックアップの設定

| 項目 | 値 |
|---|---|
| ボールト | `rc-prd`（AWS管理のキー`aws/backup`） |
| バックアップの計画 | `rc-prd`、ルール`daily` |
| 対象 | `rc-db-prd` |
| 時刻 | 毎日19:00（日本時間）に始め、60分以内に始まらなければ失敗、120分以内に終える |
| 残す日数 | 35日 |
| ボールトのロック | ガバナンスモード、残す日数は7〜35日 |
| サービスロール | `rc-backup-prd`（バックアップと復元のAWS管理ポリシー） |

コードは`infra/modules/aws/backup`と、`infra/prd/variables.tf`のlocalsの`backup`にあります。

RDS自身の自動バックアップ（7日、毎日22:00〜22:30）も残しています。7日以内の秒単位の時点への復元（ポイントインタイムリカバリ）は、こちらを使います。AWS Backupの復旧ポイントは1日1つのスナップショットです。

## 2. 復元しても引き継がれないもの

スナップショットにはDBの中身（テーブル、DBの利用者`rc_admin`と`rc_app`、`rc_app`の`rds_iam`のロール）が入ります。インスタンスの設定の一部と、インスタンスの外にあるものは引き継がれないので、復元のときに指定するか、あとで直します。

| もの | 復元したインスタンスでの扱い |
|---|---|
| インスタンスのID（DbiResourceId、`db-XXXX`） | 新しい値になる。APIのタスクロールの`rds-db:connect`の権限は元のIDを指しているので、そのままではAPIはIAM認証で接続できない |
| マスターパスワードのSecrets Managerでの管理 | 復元のときには指定できない（AWSの文書では、復元のときに指定できるのはRDS for Oracleだけ）。パスワードはスナップショットを取ったときの値のままで、元のインスタンスのシークレットはその後のローテーションで別の値になっていることがある。復元したあとに「Secrets Managerで管理」に変え、新しいシークレットを作らせる |
| IAMデータベース認証 | 復元のときに有効にする |
| DBサブネットグループ、セキュリティグループ、パラメータグループ | 指定しないと既定のもの（既定のVPCなど）になる。復元のときに元と同じものを選ぶ |
| マルチAZ、削除保護、拡張モニタリング、Performance Insights | 試すときは、料金を抑えるためにシングルAZでよい。切り替えるときは、Terraformのapplyで元の設定に戻る |
| EventBridge Schedulerの停止と起動 | 対象は`rc-db-prd`という名前のインスタンスだけ。別の名前のインスタンスは夜も止まらないので、試し終えたら消す |

## 3. 復元する

1. AWS Backup → ボールト → `rc-prd`を開き、使う復旧ポイント（リソースが`rc-db-prd`）を選び、「復元」を押す。
2. 次のように入れる。
   - DBインスタンス識別子：`rc-db-prd-restore`
   - DBインスタンスクラス：`db.t4g.micro`
   - マルチAZ：試すときは「いいえ」
   - DBサブネットグループ：`rc-db-prd`
   - パブリックアクセス：なし
   - VPCセキュリティグループ：`rc-rds-prd`だけ（`default`を外す）
   - DBパラメータグループ：`rc-db-prd`
   - IAM DB認証：有効
   - 削除保護：無効（試したあとに消すため）
   - 復元のロール：`rc-backup-prd`
3. AWS Backup → ジョブ → 復元ジョブで、状態が「完了」になるまで待つ。かかった時間を6章に書く。
4. RDS → データベース → `rc-db-prd-restore` →「変更」で、「AWS Secrets Managerでマスター認証情報を管理」を選び、「すぐに適用」で変更する。新しいシークレット（`rds!db-...`）ができる。

## 4. データを確かめる

RDSはプライベートサブネットにあり、`rc-rds-prd`はマイグレーションのタスクのセキュリティグループ（`rc-db-migrator-prd`）とAPIのタスクのセキュリティグループからの接続だけを受けます。CloudShellをVPCの中で動かし、マイグレーションのタスクと同じセキュリティグループを付けて接続します。

CloudShellはpsqlを入れるときとSecrets Managerを呼ぶときに、NATインスタンスを通ってインターネットに出ます。NATインスタンスはEventBridge Schedulerで毎日3:00に止まり、11:30に起動します。

1. EC2 → インスタンスで、`rc-nat-1a-prd`と`rc-nat-1c-prd`の状態を確かめる。止まっていれば両方を起動し、「実行中」になるまで待つ。
2. CloudShell →「アクション」→「VPC環境を作成」で、次のように作る。
   - VPC：`realtime-chat-prd`
   - サブネット：`private-subnet-1a-prd`か`private-subnet-1c-prd`
   - セキュリティグループ：`rc-db-migrator-prd`（外へはHTTPSと、RDSへの5432だけを許している）
3. psqlを入れる。

   ```bash
   sudo dnf install -y postgresql17
   ```

4. 3章の手順4でできたシークレットからパスワードを読み、接続する。`<シークレットの ARN>`は、RDSの画面の「設定」タブの「マスター認証情報ARN」。

   ```bash
   export PGPASSWORD=$(aws secretsmanager get-secret-value --secret-id '<シークレットの ARN>' --query SecretString --output text | jq -r .password)
   ```

   ```bash
   psql "host=<rc-db-prd-restore のエンドポイント> port=5432 dbname=realtime_chat user=rc_admin sslmode=verify-full sslrootcert=system"
   ```

   `sslrootcert=system`で証明書の確認に失敗するときは、RDSのCAの証明書（`global-bundle.pem`）を取得し、そのパスを`sslrootcert`に渡す。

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

   - 利用者とメッセージの数が0でない
   - メッセージの`created_at`の最大が、復旧ポイントを作った時刻より前で、その時刻に近い
   - 3つ目に`rds_iam`が出る（`rc_app`がIAM認証で接続できる）

6. 終わったら`\q`で抜け、CloudShellのVPC環境を消す。

## 5. 切り替えるか、元に戻す

### 5.1 元に戻す（試しただけのとき）

1. RDS → データベース → `rc-db-prd-restore` →「アクション」→「削除」。最終スナップショットは作らない。自動バックアップも残さない。
2. 3章の手順4でRDSが作ったシークレット（`rds!db-...`）は、インスタンスを消すとRDSが消す。Secrets Managerの画面で消える予定になっていることを確かめる。

`rc-db-prd`とアプリには何も変えていないので、ほかに戻すものはありません。

### 5.2 アプリの接続先を切り替える（元のDBが使えないとき）

この手順はまだ試していません。試すときは手順と結果を6章に足してください。

アプリはParameter Storeの`/realtime-chat/prd/ecspresso/db-host`（Terraformの`module.rds`の値）から接続先を読みます。復元したインスタンスの名前を`rc-db-prd`に変えれば、エンドポイントのホスト名は元と同じになります。

#### 準備（書き込みを止める前）

1. 3章と4章のとおりに`rc-db-prd-restore`に復元し、データを確かめておく。
2. 4章のとおりCloudShellから`rc-db-prd-restore`に接続し、Djangoのセッション（`django_session`テーブル）をすべて消す。全員がログインし直すことになる。

   ```sql
   DELETE FROM django_session;
   ```

   - スナップショットには、スナップショットを取った後にログアウトしたセッションも入っている。消さないと、期限内なら使えるようになる
   - `rc-db-prd-restore`は、書き込みを戻すまでアプリから使われないので、ここで消せば新しいセッションは混ざらない
3. 手順10の`import`ブロックを足すPRを作っておく（まだマージしない）。
4. S3のバケット`rc-tfstate-prd`の`prd/terraform.tfstate`の「バージョン」で、今の版のバージョンIDを控える。途中でやめるときにこの版に戻す。

#### 書き込みを止める

APIのタスクが1つも動いていなければ、DBに書き込むものはありません。ALBは503を返し、CloudFrontがメンテナンスのページを出します。メンテナンスのページはAPIが502〜504を返したときにだけ出るので、それだけでは書き込みは止まりません。

APIのタスクとマイグレーションのタスクを起動するのは、スケジュールとdeploy-prdです。どちらも止めます。

5. EventBridge → スケジューラー → スケジュールで、グループ`rc-prd`のスケジュール（`ecs-start-*`、`ecs-stop-*`、`rds-start-*`、`rds-stop-*`、EC2の起動と停止）をすべて無効にする。無効にしないと、作業の途中で12:00にAPIのタスクが起動したり、3:00にDBやNATインスタンスが止まったりする。
   - GitHubのActionsで、deploy-prdの実行中のrunと、prdの環境の承認を待っているrunがないことを確かめる。承認を待っているrunは「Reject」する。実行中のrunは終わるのを待つ
   - 手順12まで、deploy-prdを動かさず、承認もしない。作業していることを承認できる人に伝えておく
6. ECS → クラスター`rc-prd` → サービス`rc-api-prd`を「更新」し、タスクの数を0にする。サービスの画面で、実行中のタスクが0になるまで待つ。

#### 名前を入れ替える

名前を変えるのに削除保護を外す必要はありません。削除保護は有効のままにします。

7. 元のインスタンスの名前を`rc-db-prd-old`に変える（「すぐに適用」）。状態が「利用可能」に戻るまで待つ。
   - 元のインスタンスの状態が「停止済み」なら、先に「開始」し、「利用可能」になるまで待つ。止まっているインスタンスは名前を変えられない。起動には数分から数十分かかる
   - 元のインスタンスがもうないときは、この手順を飛ばす。手順8と手順9はそのまま進める
8. `rc-db-prd-restore`の名前を`rc-db-prd`に変える（「すぐに適用」）。状態が「利用可能」に戻るまで待つ。
9. Terraformのstateは元のインスタンス（`rc-db-prd-old`）を`module.rds.aws_db_instance.main`として持っている。手元からprdのstateからだけ外す（AWSのDBは消えない）。
   - `removed`ブロックは使えない。`module.rds`の中に同じアドレスの`resource`が残っていると、planがエラーになる。`resource`を消すには、`module.rds`の出力を使うすべての所（IAM、Parameter Store、バックアップなど）も直す必要がある
   - prdでplanやapplyを動かしている人がいないことを確かめる。`state rm`はS3のロックファイル（`prd/terraform.tfstate.tflock`）を取るので、ほかの人が動かしていると失敗する
   - prdのプロファイル（[Terraformを手元から動かす手順](terraform-local.md)の1.3）にしてから、次を動かす

   ```bash
   terraform -chdir=infra/prd init -lockfile=readonly
   ```

   ```bash
   terraform -chdir=infra/prd state rm 'module.rds.aws_db_instance.main'
   ```

   - ここから手順11のapplyが終わるまで、prdでほかのapplyをしない。stateに`module.rds.aws_db_instance.main`がない間に別のapplyをすると、DBを新しく作ろうとする

#### Terraformに取り込む

10. 準備のPR（`infra/prd`の`import`ブロック。`to = module.rds.aws_db_instance.main`、`id = "rc-db-prd"`）のブランチで手元からprdのplanをやり直し、次の変更が出ることを確かめる。
    - 復元したインスタンスの設定をコードの値（マルチAZ、削除保護、拡張モニタリング、Performance Insights）に合わせる
    - APIのタスクロールの`rds-db:connect`の権限が新しいID（DbiResourceId）を指す
    - マスターのシークレットのARNが変わり、マイグレーションの実行ロールの権限とParameter Storeの`db-master-user-secret-arn`が新しいARNを指す
    - 手順5で無効にしたスケジュール（`module.eventbridge_scheduler.aws_scheduler_schedule.main`）の`state`が`DISABLED`から`ENABLED`に戻る。Terraformのコードはスケジュールを有効にしておく形で書いてあるため
    - インスタンスの作り直し（`-/+`）が出ないこと。出たらapplyせず、下の「途中でやめるとき」に進む
11. PRをマージし、mainで手元からapplyする。applyが終わったら、PRで`import`のブロックを消す。
    - applyでスケジュールが有効に戻る。applyが終わったらすぐに、手順5と同じにすべて無効にし直す。applyが途中で失敗したときも、すぐに無効にし直す
    - 3:00と12:00の前後にはapplyしない。applyの途中でスケジュールが動き、APIのタスクが起動することがある
    - 無効にし直したら、ECSのサービス`rc-api-prd`の実行中のタスクが0であることを確かめる。タスクが起動していたら、手順6と同じに0に戻す。セッションは手順2で消してあるので、古いセッションは使えない

#### 書き込みを戻す

12. deploy-prdをmainで動かし、APIのタスクを新しいタスク定義（新しいシークレットのARN）で作り直す。DBへの接続の確認が通ることを確かめる。
    - deploy-prdはECSのサービスを更新してから、APIのロールでDBに接続できるかを確かめる。ALBのヘルスチェックはDBを見ないので、確認より先に利用者のリクエストがAPIに届く
    - 確認が失敗したら、すぐに手順6と同じにタスクの数を0に戻し、メンテナンスのページに戻してから原因を調べる。失敗したときにdeploy-prdが前のタスク定義に戻しても、そのタスク定義は元のDBで確かめたもので、復元したDBで動く保証はない
    - APIのタスクはECRからのイメージの取得などでNATインスタンスを通る。NATインスタンスが「実行中」であることを確かめておく（4章の手順1）
13. ログインとメッセージの送信ができることを確かめる。
14. 手順5で無効にしたスケジュールを、すべて有効に戻す。
15. `rc-db-prd-old`は原因を調べ終えてから、削除保護を外して消す。

#### 途中でやめるとき

元のインスタンスに戻せるのは、元のインスタンスがあって、状態が「利用可能」になり、中身が使えるときだけです。元のインスタンスがない、または壊れていて使えないときは戻さず、復元したインスタンスで先に進めます。どちらにするかは作業する人が決めます。

**元のインスタンスに戻すとき**

戻した後は、手順5で無効にしたスケジュールを有効に戻し、APIのタスクの数を2に戻します。

| 止めた所 | 戻し方 |
|---|---|
| 手順7の後 | `rc-db-prd-old`の名前を`rc-db-prd`に戻す |
| 手順8の後 | `rc-db-prd`（復元したもの）の名前を`rc-db-prd-restore`に戻し、`rc-db-prd-old`の名前を`rc-db-prd`に戻す |
| 手順9の後（applyの前） | 上の手順8の後と同じに名前を戻す。準備の手順4で控えたstateの版に戻す（[Terraformを手元から動かす手順](terraform-local.md)の4.4）。スケジュールを有効に戻してからplanを動かし、No changesになることを確かめる |
| 手順11のapplyの後 | 戻さない。applyの結果を直すPRを出して進める |

**元のインスタンスがない、または使えないとき**

- 名前は戻さない。復元したインスタンスを`rc-db-prd`のまま残す。`rc-db-prd`という名前のインスタンスがなくなると、アプリの接続先がなくなる
- stateの版も戻さない。戻したstateは元のインスタンスを持っているので、planがインスタンスを作り直そうとする
- 手順8と手順9のうち終わっていないものを、先に済ませる。手順7の後で止めたときは、どちらも終わっていない
  - 復元したインスタンスの名前が`rc-db-prd-restore`のままなら、手順8で`rc-db-prd`に変える
  - `terraform -chdir=infra/prd state list`に`module.rds.aws_db_instance.main`が出るなら、手順9でstateから外す。残っていると、手順10の`import`が同じアドレスがすでにあるためにエラーになる
- APIのタスクは0のまま、スケジュールも無効のままにする。手順10のplanが通らない原因を直すPRを出し、手順10からやり直す
- APIのタスクは、手順12のdeploy-prdで2に戻る。deploy-prdはDBへの接続を確かめる前にサービスを更新するので、確認が通る前に利用者のリクエストが復元したインスタンスに届く。確認が失敗したら、手順12のとおりすぐにタスクの数を0に戻す

## 6. 試した結果

試すたびに、表に1行足します。

| 日付 | 復旧ポイントの時刻 | 復元にかかった時間 | 確かめたこと | つまずいた点 |
|---|---|---|---|---|
| | | | | |
