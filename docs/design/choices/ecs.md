# アプリ本体をECSで動かす理由

作成日：2026-12-16

元にした文書：[ADR-0001](../../adr/0001-realtime-websocket-elasticache.md)、[ADR-0007](../../adr/0007-websocket-elasticache-serverless.md)、[構成の全体像](../architecture.md)の3.4と4.1

この選択には単独のADRがありません。この文書は、上の文書に書かれた前提から理由を整理したものです。

ここでいうECSは、ECS on Fargate（サーバーを持たずにコンテナを動かす形）です。Django（HTTPのAPIとWebSocket）をコンテナで動かします。

## 理由

- **WebSocketの接続を長く持てます。** チャットでは、画面とサーバーの間のWebSocketを開いたままにします。ECSのタスクは常に動くプロセスなので、Django Channelsで接続を持ち続けられます。Lambdaは呼ばれたときだけ動くので、接続を持つにはAPI GatewayのWebSocket APIと、接続の一覧を置くDynamoDBなどを足し、接続の管理を自分で書くことになります（ADR-0001の検討した案）。
- **入口を1つにできます。** HTTPのAPIとWebSocketを同じCloudFront、同じALB、同じECSのタスクで受けます。認証（セッションのCookie）とWAFの設定が1か所で済みます。API Gatewayを使うと入口が2つになり、認証とWAFの設定が分かれます（[構成の全体像](../architecture.md)の3.4）。
- **Djangoをそのまま動かせます。** gunicornとuvicornのワーカーでASGIのアプリとして動かし、HTTPとWebSocketを同じプロセスで受けます。Lambdaに合わせてアプリを作り変えずに済みます。
- **サーバーを管理しません。** Fargateでは、EC2のインスタンスのOSの更新や、台数の管理が要りません。
- **使わない時間に止められます。** 夜間と休日はEventBridge Schedulerでタスク数を0にし、料金を抑えます（[構成の全体像](../architecture.md)の4.1）。stgでは、さらに安いFARGATE_SPOTを使います。
- **運用の道具がそろっています。** ECS ExecでタスクのDjangoのshellに入れます。デプロイはecspressoで、1回だけのタスク（マイグレーション）とサービスの更新を同じ道具で扱えます。デプロイのサーキットブレーカー（新しいタスクが起動しないと前のタスク定義に戻す機能）も使えます。
- **マルチAZにしやすい形です。** prdではタスクを2つ置き、Fargateがタスクを1aと1cに分けて置きます。

## 引き換えにしたこと

- 動いている間は、利用者がいなくてもタスクの料金がかかります。動かす時間帯を決めることで抑えています。
- タスクが複数あるので、タスクの間でメッセージを配るElastiCacheが要ります（[ElastiCacheを導入する理由](elasticache.md)）。
- タスクを入れ替えるとWebSocketが切れます。画面がつなぎ直し、メッセージの一覧を取り直します（ADR-0007）。
- 外への通信（イメージの取得、Secrets Managerなど）のためにNATインスタンスが要ります。タスクをプライベートサブネットに置くためです。
