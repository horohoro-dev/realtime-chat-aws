# ADR-0006：WAFをCloudFrontにだけ付け、AWSのマネージドルールとIPごとの回数の制限で守る

- 状態：決定
- 日付：2026-12-06

## 背景

画面とAPIは1つのドメインのCloudFrontで受けます。画面のファイルはS3から返し、`/api/*`だけをALBに送ります（[アプリのデプロイ](../design/cicd/app-deploy.md)の7）。ALBは内部向けで、CloudFrontのVPCオリジンからだけ受けるので、WAFを通らずにALBに届く道はありません（[ADR-0005](0005-alb-cloudfront-vpc-origin.md)）。

守るアプリは次のとおりです。

- APIはDjango REST frameworkで、DB（PostgreSQL）にはDjangoのORMでつなぐ。ORMは値をパラメータとして渡す
- APIのコンテナはLinuxで動く。リクエストのパスからファイルを読むAPIや、シェルを動かすAPIはない
- Djangoの管理画面（`/admin/`）は、手元で動かすとき（`DEV_LOGIN_ENABLED`）だけ有効になる。CloudFrontは`/api/*`以外をS3に送るので、`/admin/`はAPIに届かない
- チャットのメッセージの本文は利用者が自由に書く文字列で、APIにはリクエストの本文（JSON）で届く。コードやSQL、シェルのコマンドを貼ることもある
- ログインの画面はCognitoのマネージドログイン（`auth.<環境のドメイン>`）で、このCloudFrontを通らない

AWS WAFの料金は2027-02-01から次の形に変わります（[AWS WAFの料金のページ](https://aws.amazon.com/waf/pricing/)で2026-12-06に確かめた）。切り替えは自動です。

| 項目 | 2027-02-01から | 2027-01-31まで |
|---|---|---|
| 保護するリソース（Web ACLを付けたリソース。CloudFrontのディストリビューション1つは1つ） | 1つにつき1時間0.01 USD（月に約7.30 USD） | なし |
| Web ACL、ルール、ルールグループ | 基本の料金に含まれる。1つのWeb ACLで2,500 WCUまで | Web ACLが月5 USD、ルールとルールグループが1つにつき月1 USD |
| リクエスト | 100万件あたり0.60 USD（Web ACLが検査したすべてのリクエスト） | 同じ |
| マネージドルール | プレミアムでないもの（下の表のすべてと、Bot Controlのcommon）は基本の料金に含まれる。プレミアム（Bot Controlのtargeted、Fraud Controlなど）は100万件あたり5 USDを足す | プレミアムでないものは、ルールグループとして月1 USD |
| ログ | リクエスト100万件あたり500 MBまでのCloudWatch Logsの取り込みが含まれる | 同じ |

新しい料金では、ルールを増やしても料金は変わらず、Web ACLを付けるリソースの数とリクエストの数で決まります。

## 決定

Web ACLをstgとprdのCloudFrontのディストリビューションにだけ付けます（`infra/modules/aws/wafv2`）。CloudFront用なのでus-east-1に作ります。ALBとCognitoのユーザープールには付けません。

| 優先順 | ルール | 中身 | 動き |
|---|---|---|---|
| 0 | `ip-reputation` | `AWSManagedRulesAmazonIpReputationList`。攻撃や偵察をしているIP | 止める |
| 1 | `rate-limit` | 1つのIPから5分に2000件を超えたら、下回るまで止める | 止める |
| 2 | `common` | `AWSManagedRulesCommonRuleSet`。XSS、パスをたどる攻撃（`../`）、大きすぎる本文、User-Agentのないリクエストなど | 止める |
| 3 | `known-bad-inputs` | `AWSManagedRulesKnownBadInputsRuleSet`。Log4j、Javaのデシリアライズなどの既知の悪い入力 | 止める |
| 4 | `sqli` | `AWSManagedRulesSQLiRuleSet`。クエリ、本文、ヘッダー、Cookie、パスのSQLインジェクション | 数えるだけ |

- `rate-limit`の値は画面の動きから決めます。画面は3秒ごとにメッセージを取り直すので、1つの画面で5分に約100件です。同じIPから20画面ほど開いても止まりません。
- `sqli`は中のルールをすべてCount（止めずに数える）にして入れます。チャットの本文にSQLの文が入ると当たるかもしれないので、stgでWAFのログを見て、誤検知がないことを確かめてから止める形にします。
- 誤検知が出たルールはマネージドルールの中のそのルールだけをCountにして除外します（`rule_action_overrides`）。除外した理由はモジュールのコードのコメントに書きます。
- ログはus-east-1のCloudWatch Logs（`aws-waf-logs-rc-<env>`）に送り、30日残します。誤検知を調べるために止めたリクエストと数えたリクエストだけを残します。
- Cookie（セッションとCSRFのトークン）と`X-CSRFToken`ヘッダーの値はログとリクエストのサンプルの両方で置き換えます（データ保護）。サンプルは誤検知を調べるのに使うので残します。
- 使うWCUはルールグループが合わせて1,125（700 + 200 + 200 + 25）と、回数の制限の分です。上限の2,500に余裕があります。

## 検討した案

### 付ける場所

月額は1つの環境で次の式になります。NはCloudFrontが受けるリクエストの数、N_apiはそのうち`/api/*`の数で、単位は100万件です。

| 案 | WAFの月額 | ほかに変わる費用 | そのほか |
|---|---|---|---|
| CloudFrontにだけ付ける（採用） | 7.30 + 0.60 × N | なし | 画面とAPIの両方を守る |
| CloudFrontとALBの両方に付ける | 14.60 + 0.60 × (N + N_api) | なし | APIのリクエストを2回検査する。ALBは内部向けなので、ALBのWAFで防げるものが増えない |
| ALBにだけ付ける | 7.30 + 0.60 × N_api | なし。内部向けのALBのままWeb ACLを関連付けられる | 画面を守らない |
| 画面とAPIを別々のCloudFrontにし、それぞれに付ける | 14.60 + 0.60 × N | CloudFrontのディストリビューションと証明書の管理が2つになる | 画面とAPIでルールを分けられる。ただし1つのWeb ACLの中でも、`scope_down_statement`でパス（例：`/api/`で始まるもの）にルールを絞れる |

1か所に集めても、パスでルールを分けられます。新しい料金では、リソースが増えると料金が増えるので、CloudFrontの1か所にしました。

### マネージドルールグループ

プレミアムでないルールグループを比べました。WCUと中身はAWSの文書（[Baseline rule groups](https://docs.aws.amazon.com/waf/latest/developerguide/aws-managed-rule-groups-baseline.html)、[Use-case specific rule groups](https://docs.aws.amazon.com/waf/latest/developerguide/aws-managed-rule-groups-use-case.html)、[IP reputation rule groups](https://docs.aws.amazon.com/waf/latest/developerguide/aws-managed-rule-groups-ip-rep.html)）で2026-12-06に確かめました。

| ルールグループ | WCU | 中身 | 判断 |
|---|---|---|---|
| Core rule set（`AWSManagedRulesCommonRuleSet`） | 700 | XSS、パスをたどる攻撃、リモートのファイルの読み込み、EC2のメタデータを狙うSSRF、大きすぎる本文など | 入れる。AWSの文書はどの用途でも使うことを勧めている |
| 既知の悪い入力（`AWSManagedRulesKnownBadInputsRuleSet`） | 200 | Log4j、Javaのデシリアライズ、`Host: localhost`など | 入れる。どの用途でも当てはまる |
| AmazonのIPの評判（`AWSManagedRulesAmazonIpReputationList`） | 25 | Amazonの脅威の情報で、攻撃や偵察をしているIP | 入れる。WCUが小さく、普通の利用者に当たりにくい |
| SQLデータベース（`AWSManagedRulesSQLiRuleSet`） | 200 | クエリ、本文、ヘッダー、Cookie、パスのSQLインジェクション | 数えるだけで入れる。ORMでアプリ側は防げているが、多層の守りとして入れる。チャットの本文にSQLの文が入ると誤検知するので、stgのログを見てから止める |
| Linux（`AWSManagedRulesLinuxRuleSet`） | 200 | パス、クエリ、ヘッダーのLinux向けのファイルの読み込み（`/proc/version`など） | 入れない。リクエストのパスからファイルを読むAPIがない。パスをたどる攻撃はCore rule setが見る |
| POSIX（`AWSManagedRulesUnixRuleSet`） | 100 | クエリ、本文、ヘッダーのシェルの変数（`echo $HOME`など） | 入れない。シェルを動かすAPIがない。本文を見るので、シェルのコマンドを貼ったメッセージが止まる |
| Windows（`AWSManagedRulesWindowsRuleSet`） | 200 | WindowsのシェルとPowerShellのコマンド | 入れない。Windowsを使っていない |
| PHP（`AWSManagedRulesPHPRuleSet`） | 100 | PHPの危ない関数 | 入れない。PHPを使っていない |
| WordPress（`AWSManagedRulesWordPressRuleSet`） | 100 | WordPressのパスとコマンド | 入れない。WordPressを使っていない |
| 管理画面の保護（`AWSManagedRulesAdminProtectionRuleSet`） | 100 | 管理画面のパスへの外からのアクセス | 入れない。Djangoの管理画面はprdとstgで有効にしておらず、CloudFrontも`/admin/`をAPIに送らない |
| 匿名のIP（`AWSManagedRulesAnonymousIpList`） | 50 | VPN、プロキシ、Tor、クラウドやホスティングのIP | 入れない。VPNを使う普通の利用者まで止める |
| Bot Controlのcommon（`AWSManagedRulesBotControlRuleSet`） | 調べていない | 名乗っているbotと、HTTPのライブラリからのリクエスト | 今は入れない。2027-01-31まではWeb ACLごとに月10 USDとリクエストの料金がかかる。curlやHTTPのライブラリからのリクエストを止めるルールがあるので、2027-02-01より後にstgでCountにして影響を見てから決める |

## 結果

- 例として1つの環境で月100万件（APIが80万件）なら、2027-02-01からの月額は約7.90 USDです。stgとprdの2つで月に約15.80 USDです。メッセージは3秒ごとに取り直すので、リクエストのほとんどは`/api/*`です。
- 2027-01-31までは今の料金です。Web ACLが月5 USD、ルールとルールグループが5つで月5 USD、合わせて環境ごとに月に約10 USDとリクエストの料金がかかります。`sqli`を足した分で、環境ごとに月1 USD増えます。
- 画面のファイルもCloudFrontのキャッシュから返る前にWAFが検査するので、キャッシュでリクエストの料金は減りません。
- 1つのWeb ACLに集めるので、ルールの変更が画面とAPIの両方に効きます。変更はdevelopへのマージでstgに入れ、WAFのログで誤検知がないことを確かめてから、mainへのマージでprdに入れます。
- `sqli`を止める形に変えるのは、stgで数日使ってWAFのログを見てからです。別のissueで行います。
- CognitoのマネージドログインはこのWeb ACLの外にあります。ユーザープールにWeb ACLを付けると、保護するリソースが1つ増えます（月に約7.30 USD）。利用者が少ないうちは付けません。
- VPCオリジンにしたので、ALBのパブリックIPv4（月に約7.30 USD）がなくなります。WAFの保護するリソースの料金と同じくらいです（[ADR-0005](0005-alb-cloudfront-vpc-origin.md)）。
