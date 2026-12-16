# このアプリでのCloudFrontの役割

作成日：2026-12-16

元にした文書：[ADR-0005](../../adr/0005-alb-cloudfront-vpc-origin.md)、[ADR-0006](../../adr/0006-waf-cloudfront-managed-rules.md)、[アプリのデプロイ](../cicd/app-deploy.md)の7

CloudFrontは、ブラウザから見たこのアプリの唯一の入口です。1つのドメイン（stgは`stg.horohoro-dev-rc.com`）で、パスによって送り先を分けます（[アプリのデプロイ](../cicd/app-deploy.md)の7）。

| パス | 送り先 | キャッシュ |
|---|---|---|
| `/api/*` | 内部向けのALB（VPCオリジン経由）→ ECSのDjango | しない |
| `/ws/*` | `/api/*`と同じALB。WebSocket | しない |
| それ以外 | フロントエンドのS3のバケット | する |

CloudFrontが受け持つ役割は次のとおりです。

1. **画面とAPIを同じドメインで出します。** 画面は同じオリジンの`/api/`を呼ぶので、セッションのCookieとCSRFのトークンをそのまま使えます。CORS（別のオリジンへの呼び出しを許す設定）が要りません。
2. **画面のファイルを配ります。** S3のバケットはCloudFrontのOAC（オリジンアクセスコントロール。CloudFrontだけにバケットを読ませる仕組み）からだけ読めます。名前にハッシュが付いた`assets/`のファイルは長くキャッシュし、`index.html`は毎回確かめさせます。
3. **画面のURLを`index.html`に書き換えます。** `/rooms/1`のような画面のURLを、CloudFront Functions（CloudFrontで動く小さな関数）が`/index.html`に書き換えます。SPA（1つのHTMLで画面を切り替えるアプリ）の画面をURLで直接開けるようにするためです。
4. **WAFを付ける場所です。** WAF（Webアプリへの攻撃を止めるファイアウォール）のWeb ACLはCloudFrontにだけ付けます。攻撃に使われているIPの遮断、IPごとの回数の制限、既知の攻撃の検査をここで行います（[構成の全体像](../architecture.md)の3.8、[ADR-0006](../../adr/0006-waf-cloudfront-managed-rules.md)）。
5. **ALBをインターネットに出さないための入口です。** ALBは内部向けでプライベートサブネットにあり、CloudFrontのVPCオリジン（CloudFrontがVPCの中のリソースに直接つなぐ仕組み）からだけ受けます。インターネットからALBに直接届く道がないので、WAFを通らずにAPIに届くことはありません（ADR-0005）。
6. **HTTPSで受けます。** us-east-1のACMの証明書で独自ドメインのHTTPSを受け、httpのリクエストは拒みます。
7. **止めている時間にメンテナンスのページを出します。** 夜間にAPIのタスクを0にすると、ALBが503を返します。CloudFrontはオリジンが502、503、504を返したとき、`maintenance.html`を返します。画面の`index.html`とassetsはS3から返るので、止めている間も開けます（[構成の全体像](../architecture.md)の4.1）。
8. **セキュリティのヘッダーを付けます。** S3から返す画面の応答に、AWSの管理するセキュリティのヘッダーを付けます。

CloudFrontはAPIとWebSocketの応答をキャッシュしません。`/api/*`はキャッシュを無効にするポリシー（`Managed-CachingDisabled`）を使います。
