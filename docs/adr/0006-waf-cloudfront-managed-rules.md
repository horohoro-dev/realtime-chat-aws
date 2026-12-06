# ADR-0006 WAF を CloudFront にだけ付け、AWS のマネージドルールと IP ごとの回数の制限で守る

- 状態：決定
- 日付：2026-12-06

## 背景

画面と API は、1つのドメインの CloudFront で受けます。画面のファイルは S3 から返し、`/api/*` だけを ALB に送ります（[アプリのデプロイ](../design/cicd/app-deploy.md)の 7）。ALB は内部向けで、CloudFront の VPC オリジンからだけ受けるので、WAF を通らずに ALB に届く道はありません（[ADR-0005](0005-alb-cloudfront-vpc-origin.md)）。

守るアプリは次のとおりです。

- API は Django REST framework で、DB（PostgreSQL）には Django の ORM でつなぐ。ORM は値をパラメータとして渡す
- API のコンテナは Linux で動く。リクエストのパスからファイルを読む API や、シェルを動かす API はない
- Django の管理画面（`/admin/`）は、手元で動かすとき（`DEV_LOGIN_ENABLED`）だけ有効になる。CloudFront は `/api/*` 以外を S3 に送るので、`/admin/` は API に届かない
- チャットのメッセージの本文は、利用者が自由に書く文字列で、API にはリクエストの本文（JSON）で届く。コードや SQL、シェルのコマンドを貼ることもある
- ログインの画面は Cognito のマネージドログイン（`auth.<環境のドメイン>`）で、この CloudFront を通らない

AWS WAF の料金は、2027-02-01 から次の形に変わります（[AWS WAF の料金のページ](https://aws.amazon.com/waf/pricing/)で 2026-12-06 に確かめた）。切り替えは自動です。

| 項目 | 2027-02-01 から | 2027-01-31 まで |
|---|---|---|
| 保護するリソース（Web ACL を付けたリソース。CloudFront のディストリビューション1つは1つ） | 1つにつき1時間 0.01 USD（月 約 7.30 USD） | なし |
| Web ACL、ルール、ルールグループ | 基本の料金に含まれる。1つの Web ACL で 2,500 WCU まで | Web ACL が月 5 USD、ルールとルールグループが1つにつき月 1 USD |
| リクエスト | 100 万件あたり 0.60 USD（Web ACL が検査したすべてのリクエスト） | 同じ |
| マネージドルール | プレミアムでないもの（下の表のすべてと、Bot Control の common）は基本の料金に含まれる。プレミアム（Bot Control の targeted、Fraud Control など）は 100 万件あたり 5 USD を足す | プレミアムでないものは、ルールグループとして月 1 USD |
| ログ | リクエスト 100 万件あたり 500 MB までの CloudWatch Logs の取り込みが含まれる | 同じ |

新しい料金では、ルールを増やしても料金は変わらず、Web ACL を付けるリソースの数とリクエストの数で決まります。

## 決定

Web ACL を、stg と prd の CloudFront のディストリビューションにだけ付けます（`infra/modules/aws/wafv2`）。CloudFront 用なので us-east-1 に作ります。ALB と Cognito のユーザープールには付けません。

| 優先順 | ルール | 中身 | 動き |
|---|---|---|---|
| 0 | `ip-reputation` | `AWSManagedRulesAmazonIpReputationList`。攻撃や偵察をしている IP | 止める |
| 1 | `rate-limit` | 1つの IP から5分に2000件を超えたら、下回るまで止める | 止める |
| 2 | `common` | `AWSManagedRulesCommonRuleSet`。XSS、パスをたどる攻撃（`../`）、大きすぎる本文、User-Agent のないリクエストなど | 止める |
| 3 | `known-bad-inputs` | `AWSManagedRulesKnownBadInputsRuleSet`。Log4j、Java のデシリアライズなどの既知の悪い入力 | 止める |
| 4 | `sqli` | `AWSManagedRulesSQLiRuleSet`。クエリ、本文、ヘッダー、Cookie、パスの SQL インジェクション | 数えるだけ |

- `rate-limit` の値は、画面の動きから決めます。画面は3秒ごとにメッセージを取り直すので、1つの画面で5分に約100件です。同じ IP から20画面ほど開いても止まりません。
- `sqli` は、中のルールをすべて Count（止めずに数える）にして入れます。チャットの本文に SQL の文が入ると当たるかもしれないので、stg で WAF のログを見て、誤検知がないことを確かめてから止める形にします。
- 誤検知が出たルールは、マネージドルールの中のそのルールだけを Count にして除外します（`rule_action_overrides`）。除外した理由は、モジュールのコードのコメントに書きます。
- ログは us-east-1 の CloudWatch Logs（`aws-waf-logs-rc-<env>`）に送り、30日残します。誤検知を調べるために、止めたリクエストと数えたリクエストだけを残します。
- Cookie（セッションと CSRF のトークン）と `X-CSRFToken` ヘッダーの値は、ログとリクエストのサンプルの両方で置き換えます（データ保護）。サンプルは誤検知を調べるのに使うので残します。
- 使う WCU は、ルールグループが合わせて 1,125（700 + 200 + 200 + 25）と、回数の制限の分です。上限の 2,500 に余裕があります。

## 検討した案

### 付ける場所

月額は、1つの環境で次の式になります。N は CloudFront が受けるリクエストの数、N_api はそのうち `/api/*` の数で、単位は 100 万件です。

| 案 | WAF の月額 | ほかに変わる費用 | そのほか |
|---|---|---|---|
| CloudFront にだけ付ける（採用） | 7.30 + 0.60 × N | なし | 画面と API の両方を守る |
| CloudFront と ALB の両方に付ける | 14.60 + 0.60 × (N + N_api) | なし | API のリクエストを2回検査する。ALB は内部向けなので、ALB の WAF で防げるものが増えない |
| ALB にだけ付ける | 7.30 + 0.60 × N_api | ALB をインターネット向けに戻すので、パブリック IPv4 が月 約 7.30 USD かかる | 画面を守らない。CloudFront を通らない道が開く |
| 画面と API を別々の CloudFront にし、それぞれに付ける | 14.60 + 0.60 × N | CloudFront のディストリビューションと証明書の管理が2つになる | 画面と API でルールを分けられる。ただし、1つの Web ACL の中でも、`scope_down_statement` でパス（例：`/api/` で始まるもの）にルールを絞れる |

1か所に集めても、パスでルールを分けられます。新しい料金では、リソースが増えると料金が増えるので、CloudFront の1か所にしました。

### マネージドルールグループ

プレミアムでないルールグループを比べました。WCU と中身は、AWS の文書（[Baseline rule groups](https://docs.aws.amazon.com/waf/latest/developerguide/aws-managed-rule-groups-baseline.html)、[Use-case specific rule groups](https://docs.aws.amazon.com/waf/latest/developerguide/aws-managed-rule-groups-use-case.html)、[IP reputation rule groups](https://docs.aws.amazon.com/waf/latest/developerguide/aws-managed-rule-groups-ip-rep.html)）で 2026-12-06 に確かめました。

| ルールグループ | WCU | 中身 | 判断 |
|---|---|---|---|
| Core rule set（`AWSManagedRulesCommonRuleSet`） | 700 | XSS、パスをたどる攻撃、リモートのファイルの読み込み、EC2 のメタデータを狙う SSRF、大きすぎる本文など | 入れる。AWS の文書は、どの用途でも使うことを勧めている |
| 既知の悪い入力（`AWSManagedRulesKnownBadInputsRuleSet`） | 200 | Log4j、Java のデシリアライズ、`Host: localhost` など | 入れる。どの用途でも当てはまる |
| Amazon の IP の評判（`AWSManagedRulesAmazonIpReputationList`） | 25 | Amazon の脅威の情報で、攻撃や偵察をしている IP | 入れる。WCU が小さく、普通の利用者に当たりにくい |
| SQL データベース（`AWSManagedRulesSQLiRuleSet`） | 200 | クエリ、本文、ヘッダー、Cookie、パスの SQL インジェクション | 数えるだけで入れる。ORM でアプリ側は防げているが、多層の守りとして入れる。チャットの本文に SQL の文が入ると誤検知するので、stg のログを見てから止める |
| Linux（`AWSManagedRulesLinuxRuleSet`） | 200 | パス、クエリ、ヘッダーの Linux 向けのファイルの読み込み（`/proc/version` など） | 入れない。リクエストのパスからファイルを読む API がない。パスをたどる攻撃は Core rule set が見る |
| POSIX（`AWSManagedRulesUnixRuleSet`） | 100 | クエリ、本文、ヘッダーのシェルの変数（`echo $HOME` など） | 入れない。シェルを動かす API がない。本文を見るので、シェルのコマンドを貼ったメッセージが止まる |
| Windows（`AWSManagedRulesWindowsRuleSet`） | 200 | Windows のシェルと PowerShell のコマンド | 入れない。Windows を使っていない |
| PHP（`AWSManagedRulesPHPRuleSet`） | 100 | PHP の危ない関数 | 入れない。PHP を使っていない |
| WordPress（`AWSManagedRulesWordPressRuleSet`） | 100 | WordPress のパスとコマンド | 入れない。WordPress を使っていない |
| 管理画面の保護（`AWSManagedRulesAdminProtectionRuleSet`） | 100 | 管理画面のパスへの外からのアクセス | 入れない。Django の管理画面は prd と stg で有効にしておらず、CloudFront も `/admin/` を API に送らない |
| 匿名の IP（`AWSManagedRulesAnonymousIpList`） | 50 | VPN、プロキシ、Tor、クラウドやホスティングの IP | 入れない。VPN を使う普通の利用者まで止める |
| Bot Control の common（`AWSManagedRulesBotControlRuleSet`） | 調べていない | 名乗っている bot と、HTTP のライブラリからのリクエスト | 今は入れない。2027-01-31 までは Web ACL ごとに月 10 USD とリクエストの料金がかかる。curl や HTTP のライブラリからのリクエストを止めるルールがあるので、2027-02-01 より後に、stg で Count にして影響を見てから決める |

## 結果

- 例として、1つの環境で月 100 万件（API が 80 万件）なら、2027-02-01 からの月額は 約 7.90 USD です。stg と prd の2つで月 約 15.80 USD です。メッセージは3秒ごとに取り直すので、リクエストのほとんどは `/api/*` です。
- 2027-01-31 までは今の料金です。Web ACL が月 5 USD、ルールとルールグループが5つで月 5 USD、合わせて環境ごとに月 約 10 USD とリクエストの料金がかかります。`sqli` を足した分で、環境ごとに月 1 USD 増えます。
- 画面のファイルも、CloudFront のキャッシュから返る前に WAF が検査するので、キャッシュでリクエストの料金は減りません。
- 1つの Web ACL に集めるので、ルールの変更が画面と API の両方に効きます。変更は、develop へのマージで stg に入れ、WAF のログで誤検知がないことを確かめてから、main へのマージで prd に入れます。
- `sqli` を止める形に変えるのは、stg で数日使って WAF のログを見てからです。別の issue で行います。
- Cognito のマネージドログインは、この Web ACL の外にあります。ユーザープールに Web ACL を付けると、保護するリソースが1つ増えます（月 約 7.30 USD）。利用者が少ないうちは付けません。
- VPC オリジンにしたので、ALB のパブリック IPv4（月 約 7.30 USD）がなくなります。WAF の保護するリソースの料金と同じくらいです（[ADR-0005](0005-alb-cloudfront-vpc-origin.md)）。
