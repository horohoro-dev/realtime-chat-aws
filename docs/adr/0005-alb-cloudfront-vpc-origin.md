# ADR-0005 ALB を内部向けにし、CloudFront の VPC オリジンからだけ受ける

- 状態：決定
- 日付：2026-12-06

## 背景

画面と API は、1つのドメインの CloudFront で受け、`/api/*` を ALB に送ります（[アプリのデプロイ](../design/cicd/app-deploy.md)の 7）。WAF は CloudFront に付けます（[構成の全体像](../design/architecture.md)の 3.8）。

ALB をインターネット向けにして、SG で CloudFront のオリジン向けのアドレス（AWS の管理するプレフィックスリスト）からの HTTPS だけを受ける形では、ALB を絞り切れません。このアドレスは、ほかの人が作った CloudFront のディストリビューションも使います。WAF の付いていないディストリビューションを作り、オリジンに私たちの ALB を指定すれば、WAF を通らずに ALB に届きます。

## 決定

ALB を内部向けにしてプライベートサブネットに置き、CloudFront の VPC オリジンでつなぎます。stg と prd の両方で同じ形にします。

- `infra/modules/aws/alb`：`internal = true`、プライベートサブネット（1a と 1c）に置く
- `infra/modules/aws/cloudfront`：`aws_cloudfront_vpc_origin` で ALB をオリジンにし、`/api/*` のオリジンを `vpc_origin_config` にする
  - CloudFront から ALB へは、今までどおり HTTPS（TLS 1.2）でつなぐ
  - オリジンのドメイン名は `alb.<環境のドメイン>` のままにする。ALB に届く Host と、TLS の SNI がこの名前になるので、ALB の証明書（ap-northeast-1 の ACM）と Django の `ALLOWED_HOSTS` を変えずに済む
- `infra/modules/aws/security_group`：ALB の SG は、CloudFront が VPC オリジンを作るときに VPC に作る SG（`CloudFront-VPCOrigins-Service-SG`）からの 443 だけを受ける。この SG は Terraform で作らないので、VPC オリジンを作った後に名前で読む

## 検討した案

### 案1：CloudFront が付ける秘密のヘッダーを、ALB のリスナーのルールで確かめる

ALB はインターネット向けのままにします。CloudFront のオリジンにカスタムヘッダー（ランダムな名前と値）を付け、ALB のリスナーで、そのヘッダーがあるリクエストだけを転送し、ほかは 403 を返します。

### 案2：CloudFront の VPC オリジン（採用）

ALB を内部向けにし、CloudFront が VPC の中に置く ENI からだけつなぎます。

### 比べたこと

| 観点 | 案1：秘密のヘッダー | 案2：VPC オリジン |
|---|---|---|
| 絞る仕組み | アプリの層（ヘッダーの値）。値を知れば、インターネットから ALB に届く | ネットワークの層。ALB にパブリックな IP がなく、インターネットからは届かない |
| 秘密の値が state に残るか | 残る。値を Terraform で作ると state とディストリビューションの設定に入る。入れ替えは、CloudFront と ALB の両方を、順番を守って変える | 秘密の値はない |
| ALB の証明書と `alb.` のレコード | 要る（CloudFront から HTTPS でつなぐため） | 証明書は要る（HTTPS でつなぐため）。`alb.` のレコードは、オリジンのドメイン名を ALB の証明書の名前に合わせるために残す |
| 料金 | 変わらない。インターネット向けの ALB は、AZ ごとにパブリック IPv4（1時間 0.005 USD）を使うので、2つの AZ で月 約 7.3 USD かかり続ける | VPC オリジンに追加の料金はない。パブリック IPv4 の料金がなくなり、環境ごとに月 約 7.3 USD 下がる |
| ALB を作り直すか | 作り直さない | 作り直す（`internal` は作り直しの属性）。apply の間、API が止まる |
| WebSocket（Step 5） | 使える | 文書の非対応の一覧（gRPC など）には入っていない。stg で確かめる |

秘密の値の管理と入れ替えがなく、ALB の外側の口がなくなるので、案2にしました。AWS の文書（[Restrict access to Application Load Balancers](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/restrict-access-to-load-balancer.html)）には、プライベートサブネットの内部向けの ALB を VPC オリジンで CloudFront につなげることが書かれています。どちらの案を勧めるかは書かれていません。

## 結果

- stg と prd の ALB は、apply で作り直されます。古い ALB が消えてから、新しい ALB、VPC オリジン（作るのに最大15分）、ディストリビューションの更新が終わるまで、`/api/*` は 502〜504 になり、メンテナンスのページが出ます。人が使っていない時間に apply します。ターゲットグループは作り直されないので、ecspresso の設定と ECS のサービスは変えません。
- apply が途中で失敗したとき（VPC オリジンが作れない、`CloudFront-VPCOrigins-Service-SG` が読めないなど）は、古い ALB がもうないので、`/api/*` はメンテナンスのページのままになります。
  - まず、同じ commit で plan と apply をやり直します。Terraform は、できたリソースを state に持っているので、残りだけを作ります。SG がまだできていないことによる失敗は、数分待ってからやり直せば通る見込みです。
  - やり直しても通らないときは、原因（AWS のエラーの文）を調べて、コードを直す PR を出します。インターネット向けの ALB とプレフィックスリストの形には戻しません。その形に戻すと、この ADR で閉じた、WAF を避けて ALB に届く道がまた開くためです。
  - prd では、stg で同じ apply が通ったことを確かめてから apply します。
- 次の点は、AWS の文書に書かれていませんでした。stg の apply の後に確かめ、違っていたらこの ADR を直します。
  - VPC オリジンでも、オリジンのドメイン名（`alb.<環境のドメイン>`）が Host と SNI になること
  - `CloudFront-VPCOrigins-Service-SG` が、VPC オリジンを作り終えた時点でできていること
  - WebSocket が通ること（Step 5 で使う）
- VPC オリジンは、東京リージョンの AZ ID `apne1-az3` では使えません。stg と prd のサブネットの AZ ID が `apne1-az3` でないことを確かめてから apply します。
- ALB にはインターネットから届かないので、ALB に直接つないで確かめることはできなくなります。確かめるときは、CloudFront の URL を使います。
