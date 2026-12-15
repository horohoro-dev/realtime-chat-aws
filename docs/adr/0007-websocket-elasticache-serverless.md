# ADR-0007：WebSocketをgunicornとuvicornで受け、配信にElastiCache Serverlessを時間外も動かしたまま使う

- 状態：決定
- 日付：2026-12-06

## 背景

[ADR-0001](0001-realtime-websocket-elasticache.md)で、チャットのリアルタイム通信をECSのDjango（Django Channels）のWebSocketで受け、タスクの間の配信にElastiCache（Valkey）を使うと決めました。Step 5で作る前に、次の点が決まっていませんでした。

- WebSocketを受けるASGIのサーバー
- WebSocketのパスと認証
- ElastiCacheの形（ノードかServerlessか）と、夜間と休日の扱い（[構成の全体像](../design/architecture.md)の4）
- CloudFrontとALBのアイドルタイムアウトで接続が切れること（ADR-0001の「確かめること」）

前提は次のとおりです。

- Django Channelsのchannel layer（タスクの間でメッセージを渡す仕組み）は、配信の途中のメッセージと、どの接続がどのルームにいるかを一時的に持つだけです。メッセージはRDSに保存します。channel layerを消しても、失うデータはありません。
- stgとprdは日本時間の12:00〜翌3:00だけ動かし、時間外はECSのタスクを0にします（[構成の全体像](../design/architecture.md)の4.1）。
- ALBのアイドルタイムアウトは60秒（既定値）です。CloudFrontはWebSocketでデータが約10分流れないと接続を切るとされ、この値は変えられません（[AWS re:Post](https://repost.aws/questions/QU05nkjxdfRC2E67FGICmP3g/how-to-increase-cloudfront-websockets-idle-timeout)）。
- タスクを止めるとき、ALBは10秒待って残った接続を切ります（`infra/modules/aws/alb`の`deregistration_delay`）。

東京リージョンのElastiCacheのValkeyの料金は次のとおりです（AWSの価格表で2026-12-06に確かめた）。

| 項目 | 料金 |
|---|---|
| ノードcache.t4g.micro | 1時間0.02 USD（月に約14.6 USD） |
| Serverlessのデータ | 1 GB時0.101 USD。最小100 MBで数えるので、月に約7.4 USDから |
| Serverlessの処理（ECPU） | 100万あたり0.0027 USD |

## 決定

### サーバー

- バックエンドはgunicornのワーカーをuvicorn（`uvicorn-worker`）にして、ASGIで動かします。HTTPのAPIとWebSocketを同じプロセスで受けます。

### WebSocketの入口と認証

- パスは`/ws/rooms/<room_id>/`にします。CloudFrontに`/ws/*`の経路を足し、APIと同じALBに送ります。キャッシュせず、Host以外のヘッダーとCookieをALBに渡します。
- 認証はHTTPのAPIと同じセッションのCookieで行います（Django Channelsの`AuthMiddlewareStack`）。Originが画面のオリジン（環境変数`APP_ORIGIN`）でない接続と、Originのない接続は拒みます（`OriginValidator`）。`ALLOWED_HOSTS`はCloudFrontがALBに送るときのHost（ALBのホスト）で、画面のオリジンと一致しないので、`AllowedHostsOriginValidator`は使えません。
- ログインしていない接続と、ルームのメンバーでない接続は拒みます。
- つないだ後に資格がなくなった接続は、次のときに閉じます。配信やpingのたびには確かめ直しません。
  - ログアウトしたとき、ルームのメンバーから外されたとき：サーバーがその利用者の接続を閉じます。Djangoのシグナル（`user_logged_out`、`Membership`の削除）で知らせます。
  - 接続から1時間たったとき：サーバーが閉じます。セッションの期限切れなど知らせのない変化は、画面がつなぎ直すときの確認で反映します。

### 接続を保つこと

- 画面は30秒ごとにpingを送り、サーバーはpongを返します。ALBのアイドルタイムアウトは60秒のままにします。
- 切れたら、画面がつなぎ直します。つなぎ直したら、切れていた間のメッセージを取りこぼさないようにメッセージの一覧をAPIで取り直します。タスクの入れ替えで接続が切れたときも同じです。

### ElastiCache

- stgとprdにElastiCache Serverless（Valkey）を1つずつ置きます。Serverlessは複数のAZに分けて置かれるので、prdにレプリカを足す設定は要りません。
- 時間外も動かしたままにします。料金はstgとprdで月に約15 USDの見込みです。
- 通信はTLSで暗号化します（Serverlessでは必須）。受ける通信はセキュリティグループでECSのタスクからだけにします。
- 接続先はECSのタスクに環境変数で渡します。

### channel layer

Serverlessはクラスターモードでしか使えません。クラスターモードでは、1つの命令で扱うキーが同じスロットにないと、命令が拒まれます（CROSSSLOT）。channels_redisのchannel layerがクラスターモードで動くかを次の順に試し、動いたほうを使うと決めていました。

1. channels_redisの標準のchannel layer（`RedisChannelLayer`）
2. 1が動かなければ、Pub/Subのchannel layer（`RedisPubSubChannelLayer`）
3. それでも動かなければ、ノード（cache.t4g.micro、クラスターモードなし）に変え、このADRを置き換える

試した結果（2026-12-06、channels_redis 4.3.0）：手元のredis-serverを1台ですべてのスロットを持つクラスターモードで動かし、Serverlessと同じくCROSSSLOTの決まりが効く形で試しました。

| channel layer | 結果 |
|---|---|
| `RedisChannelLayer` | グループに接続が1つなら動く。グループに別のチャンネルの接続が2つ以上あると、`group_send`が`ClusterCrossSlotError`（Keys in request don't hash to the same slot）で失敗する |
| `RedisPubSubChannelLayer` | 3つのlayer、6つの接続のグループへの配信、特定のチャンネルへの送信、40秒何も送らなかった後の配信が、すべて動いた |

この結果から、channel layerは`RedisPubSubChannelLayer`にします。ローカル、E2E、stg、prdで同じものを使います（`backend/config/settings/base.py`）。

- Pub/Subの配信はキーに残らず、その時点で購読しているタスクにだけ届きます。配信の途中でタスクが止まったときに届かなかったメッセージは、画面がつなぎ直して一覧を取り直すときに埋まります。
- タスクとValkeyの購読の接続が切れてからつなぎ直すまでの間（数秒）の配信も届きません。WebSocketは開いたままなので、画面はつなぎ直さず、届かなかったメッセージは、タブに戻ったとき、WebSocketが切れたとき、接続の寿命（1時間）のどれかで一覧を取り直すまで出ません。ログアウトとメンバーの削除の「接続を閉じる」知らせも同じで、届かなければ、その接続は寿命まで残ります。channels_redis 4.3.0は購読の接続が切れたことをアプリに知らせないので、切れたときにWebSocketを閉じてつなぎ直させることはしていません。
- 購読の接続が相手の応答のないまま切れずに残る（half-open）と、配信が止まったことに気づけません。channels_redisは0.1秒の期限で受信を待ち、期限切れを例外にしないので、`socket_timeout`では切れません。そのため30秒ごとにPINGを送ります（redis-pyの`health_check_interval`）。PINGにTCPの確認が来なければ、OSが再送をあきらめたとき（Linuxの既定で約15分）に接続が切れ、channels_redisがつなぎ直して購読し直します。ValkeyがTCPには応答するのにPINGに答えない場合は、気づけません。これより早く気づく仕組み（TCPの再送の期限を縮める、PONGの期限を作る）は、まれな場合のために設定と分岐が増えるので入れません。
- Pub/Subのチャンネルは、ValkeyのDBの番号では分かれません。同じValkeyを使う開発のDjangoとE2Eは、channel layerの`prefix`で分けます。
- 本物のServerlessでの動きはstgに置いた後に確かめます。動かなければ、上の3に進みます。

## 検討した案

### ElastiCacheの形と時間外の扱い

| 案 | 月の料金（stgとprd） | 良い点 | 気になる点 |
|---|---|---|---|
| Serverlessを動かしたまま（採用） | 約15 USD | 仕組みを足さない。prdのAZの障害にも備わる | クラスターモードなので、channels_redisの標準のchannel layerは使えない（上の「channel layer」） |
| Serverlessを時間外は消す | 約9.2 USD | 料金が一番安い | 止める機能がないので、消して作り直す仕組み（EventBridge SchedulerとLambdaなど）が要る。作り直すと接続先の名前が変わるので、タスクの起動の前に接続先を書き換える必要がある。安くなるのは月に約5.6 USD |
| ノードを動かしたまま | 約44 USD（stg 1台、prdはレプリカと2台） | channels_redisがそのまま動く | 料金がServerlessの約3倍 |
| ノードを時間外は消す | 約27 USD | channels_redisがそのまま動く | 消して作り直す仕組みが要り、作り直しに5〜10分かかる。それでもServerlessを動かしたままより高い |

### ASGIのサーバー

| 案 | 良い点 | 気になる点 |
|---|---|---|
| gunicorn＋uvicornのワーカー（採用） | 今のgunicornの起動とワーカーの管理を残せる。WebSocketで使われた例が多い | 依存が1つ増える |
| daphne | Django Channelsの公式のサーバー | gunicornの設定を作り直す |
| gunicornのASGIの対応 | 依存が増えない | 対応が新しく、Django Channelsで使われた例が少ない |

### 接続を保つ方法

| 案 | 良い点 | 気になる点 |
|---|---|---|
| 30秒ごとのping（採用） | ALBとCloudFrontのどちらのタイムアウトにもかからない。切れたことに早く気づける | 接続ごとに小さな通信が増える |
| ALBのアイドルタイムアウトを延ばす | 画面の作りが簡単 | CloudFrontの約10分の制限は残る。切れたことに気づくのが遅い |

## 結果

- 良くなること：channel layerの料金が月に約15 USDで済み、時間外の止め方を作らなくて済みます。prdのElastiCacheはAZの障害にも備わります。
- 増えること：channel layerがPub/Subなので、配信の途中でタスクが止まったときや、Valkeyとの接続が一瞬切れたときのメッセージは届きません。画面が一覧を取り直すことで埋めます（上の「channel layer」）。
- 確かめること：
  - stgのServerlessで、`RedisPubSubChannelLayer`の配信が動くこと
  - タスクの入れ替えで接続が切れたあと、画面がつなぎ直してメッセージを取りこぼさないこと
