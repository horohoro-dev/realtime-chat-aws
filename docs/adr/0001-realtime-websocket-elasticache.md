# ADR-0001：リアルタイム通信をECS上のWebSocketとElastiCacheで行う

- 状態：決定
- 日付：2026-11-25

## 背景

チャットでは、相手が送ったメッセージを画面の再読み込みなしで表示する必要があります。

prdではECSのタスクを2つのAZに2つ以上置きます。利用者Aがタスク1に、利用者Bがタスク2にWebSocketでつないでいる場合、タスク1が受けたメッセージをタスク2にも渡す仕組みが要ります。

## 決定

- WebSocketを使い、ECS on FargateのDjango（Django Channels）で受けます。
- WebSocketはCloudFrontとALBを通します。HTTPのAPIと同じ入口です。
- タスクの間のメッセージの配信には、ElastiCache（Valkey）のPub/Subを使います。Django Channelsの配信の仕組み（channel layer）の保存先にします。
- メッセージの保存はRDS（PostgreSQL）で行います。ElastiCacheにはメッセージを保存しません。

## 検討した案

| 案 | 良い点 | 気になる点 |
|---|---|---|
| ECS＋Django Channels＋ElastiCache（採用） | HTTPのAPIと同じECS、ALB、認証、WAFで済む | ElastiCacheの料金が常にかかる |
| API GatewayのWebSocket API＋Lambda＋DynamoDB | サーバーレスで、使わない時間の料金がほぼかからない | 入口が2つになり、認証とWAFの設定が分かれる。接続の管理を自分で書く |
| RDSのLISTEN/NOTIFYで配信する | ElastiCacheが要らない | 保存と配信が同じDBに乗り、DBの障害がそのままチャットの停止になる。Django Channelsの標準の配信の仕組みはRedis系が前提 |
| 定期的にAPIを呼ぶ（ポーリング） | インフラが増えない | 即時に届かない。利用者が増えると無駄な問い合わせが増える |

## 結果

- 良くなること：HTTPのAPIとWebSocketが同じ入口、同じ認証（セッションのCookie）、同じWAFで守られます。
- 増えること：ElastiCacheの構築、監視、料金。ElastiCacheはノードを止められない見込みのため、夜間と休日の停止の方法を別に決めます。
- 確かめること：CloudFrontとALBでのWebSocketの接続の時間切れ（アイドルタイムアウト）の値と、ECSのタスクを入れ替えるときに接続が切れる影響
