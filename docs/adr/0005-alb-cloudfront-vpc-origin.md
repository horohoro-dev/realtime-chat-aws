# ADR-0005：ALBを内部向けにし、CloudFrontのVPCオリジンからだけ受ける

- 状態：決定
- 日付：2026-12-06

## 背景

画面とAPIは1つのドメインのCloudFrontで受け、`/api/*`をALBに送ります（[アプリのデプロイ](../design/cicd/app-deploy.md)の7）。WAFはCloudFrontに付けます（[構成の全体像](../design/architecture.md)の3.8）。

ALBをインターネット向けにして、SGでCloudFrontのオリジン向けのアドレス（AWSの管理するプレフィックスリスト）からのHTTPSだけを受ける形では、ALBを絞り切れません。このアドレスは、ほかの人が作ったCloudFrontのディストリビューションも使います。WAFの付いていないディストリビューションを作り、オリジンに私たちのALBを指定すれば、WAFを通らずにALBに届きます。

## 決定

ALBを内部向けにしてプライベートサブネットに置き、CloudFrontのVPCオリジンでつなぎます。stgとprdの両方で同じ形にします。

- `infra/modules/aws/alb`：`internal = true`、プライベートサブネット（1aと1c）に置く
- `infra/modules/aws/cloudfront`：`aws_cloudfront_vpc_origin`でALBをオリジンにし、`/api/*`のオリジンを`vpc_origin_config`にする
  - CloudFrontからALBへは、今までどおりHTTPS（TLS 1.2）でつなぐ
  - オリジンのドメイン名は`alb.<環境のドメイン>`のままにする。ALBに届くHostと、TLSのSNIがこの名前になるので、ALBの証明書（ap-northeast-1のACM）とDjangoの`ALLOWED_HOSTS`を変えずに済む
- `infra/modules/aws/security_group`：ALBのSGは、CloudFrontがVPCオリジンを作るときにVPCに作るSG（`CloudFront-VPCOrigins-Service-SG`）からの443だけを受ける。このSGはTerraformで作らないので、VPCオリジンを作った後に名前で読む

## 検討した案

### 案1：CloudFrontが付ける秘密のヘッダーを、ALBのリスナーのルールで確かめる

ALBはインターネット向けのままにします。CloudFrontのオリジンにカスタムヘッダー（ランダムな名前と値）を付け、ALBのリスナーで、そのヘッダーがあるリクエストだけを転送し、ほかは403を返します。

### 案2：CloudFrontのVPCオリジン（採用）

ALBを内部向けにし、CloudFrontがVPCの中に置くENIからだけつなぎます。

### 比べたこと

| 観点 | 案1：秘密のヘッダー | 案2：VPCオリジン |
|---|---|---|
| 絞る仕組み | アプリの層（ヘッダーの値）。値を知れば、インターネットからALBに届く | ネットワークの層。ALBにパブリックなIPがなく、インターネットからは届かない |
| 秘密の値がstateに残るか | 残る。値をTerraformで作るとstateとディストリビューションの設定に入る。入れ替えではCloudFrontとALBの両方を順番を守って変える | 秘密の値はない |
| ALBの証明書と`alb.`のレコード | 要る（CloudFrontからHTTPSでつなぐため） | 証明書は要る（HTTPSでつなぐため）。`alb.`のレコードはオリジンのドメイン名をALBの証明書の名前に合わせるために残す |
| 料金 | 変わらない。インターネット向けのALBは、AZごとにパブリックIPv4（1時間0.005 USD）を使うので、2つのAZで月に約7.3 USDかかり続ける | VPCオリジンに追加の料金はない。パブリックIPv4の料金がなくなり、環境ごとに月に約7.3 USD下がる |
| ALBを作り直すか | 作り直さない | 作り直す（`internal`は作り直しの属性）。applyの間、APIが止まる |
| WebSocket（Step 5） | 使える | 文書の非対応の一覧（gRPCなど）には入っていない。stgで確かめる |

秘密の値の管理と入れ替えがなく、ALBの外側の口がなくなるので、案2にしました。AWSの文書（[Restrict access to Application Load Balancers](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/restrict-access-to-load-balancer.html)）には、プライベートサブネットの内部向けのALBをVPCオリジンでCloudFrontにつなげることが書かれています。どちらの案を勧めるかは書かれていません。

## 結果

- stgとprdのALBはapplyで作り直されます。古いALBが消えてから、新しいALB、VPCオリジン（作るのに最大15分）、ディストリビューションの更新が終わるまで、`/api/*`は502〜504になり、メンテナンスのページが出ます。人が使っていない時間にapplyします。ターゲットグループは作り直されないので、ecspressoの設定とECSのサービスは変えません。
- applyが途中で失敗したとき（VPCオリジンが作れない、`CloudFront-VPCOrigins-Service-SG`が読めないなど）は、古いALBがもうないので、`/api/*`はメンテナンスのページのままになります。
  - まず同じcommitでplanとapplyをやり直します。Terraformはできたリソースをstateに持っているので、残りだけを作ります。SGがまだできていないことによる失敗は、数分待ってからやり直せば通る見込みです。
  - やり直しても通らないときは、原因（AWSのエラーの文）を調べて、コードを直すPRを出します。インターネット向けのALBとプレフィックスリストの形には戻しません。その形に戻すと、このADRで閉じた、WAFを避けてALBに届く道がまた開くためです。
  - prdでは、stgで同じapplyが通ったことを確かめてからapplyします。
- 次の点は、AWSの文書に書かれていませんでした。stgのapplyの後に確かめ、違っていたらこのADRを直します。
  - VPCオリジンでも、オリジンのドメイン名（`alb.<環境のドメイン>`）がHostとSNIになること
  - `CloudFront-VPCOrigins-Service-SG`が、VPCオリジンを作り終えた時点でできていること
  - WebSocketが通ること（Step 5で使う）
- VPCオリジンは東京リージョンのAZ ID `apne1-az3`では使えません。stgとprdのサブネットのAZ IDが`apne1-az3`でないことを確かめてからapplyします。
- ALBにはインターネットから届かないので、ALBに直接つないで確かめることはできなくなります。確かめるときはCloudFrontのURLを使います。
