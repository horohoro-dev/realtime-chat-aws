# ADR-0007 WebSocket を gunicorn と uvicorn で受け、配信に ElastiCache Serverless を時間外も動かしたまま使う

- 状態：決定
- 日付：2026-12-06

## 背景

[ADR-0001](0001-realtime-websocket-elasticache.md) で、チャットのリアルタイム通信を ECS の Django（Django Channels）の WebSocket で受け、タスクの間の配信に ElastiCache（Valkey）を使うと決めました。Step 5 で作る前に、次の点が決まっていませんでした。

- WebSocket を受ける ASGI のサーバー
- WebSocket のパスと認証
- ElastiCache の形（ノードか Serverless か）と、夜間と休日の扱い（[構成の全体像](../design/architecture.md)の 4）
- CloudFront と ALB のアイドルタイムアウトで接続が切れること（ADR-0001 の「確かめること」）

前提は次のとおりです。

- Django Channels の channel layer（タスクの間でメッセージを渡す仕組み）は、配信の途中のメッセージと、どの接続がどのルームにいるかを一時的に持つだけです。メッセージは RDS に保存します。channel layer を消しても、失うデータはありません。
- stg と prd は日本時間の 12:00〜翌 3:00 だけ動かし、時間外は ECS のタスクを 0 にします（[構成の全体像](../design/architecture.md)の 4.1）。
- ALB のアイドルタイムアウトは 60 秒（既定値）です。CloudFront は、WebSocket でデータが約 10 分流れないと接続を切るとされ、この値は変えられません（[AWS re:Post](https://repost.aws/questions/QU05nkjxdfRC2E67FGICmP3g/how-to-increase-cloudfront-websockets-idle-timeout)）。
- タスクを止めるとき、ALB は 10 秒待って残った接続を切ります（`infra/modules/aws/alb` の `deregistration_delay`）。

東京リージョンの ElastiCache の Valkey の料金は次のとおりです（AWS の価格表で 2026-12-06 に確かめた）。

| 項目 | 料金 |
|---|---|
| ノード cache.t4g.micro | 1時間 0.02 USD（月 約 14.6 USD） |
| Serverless のデータ | 1 GB 時 0.101 USD。最小 100 MB で数えるので、月 約 7.4 USD から |
| Serverless の処理（ECPU） | 100 万あたり 0.0027 USD |

## 決定

### サーバー

- バックエンドは、gunicorn のワーカーを uvicorn（`uvicorn-worker`）にして、ASGI で動かします。HTTP の API と WebSocket を同じプロセスで受けます。

### WebSocket の入口と認証

- パスは `/ws/rooms/<room_id>/` にします。CloudFront に `/ws/*` の経路を足し、API と同じ ALB に送ります。キャッシュせず、Host 以外のヘッダーと Cookie を ALB に渡します。
- 認証は、HTTP の API と同じセッションの Cookie で行います（Django Channels の `AuthMiddlewareStack`）。Origin が画面のオリジン（環境変数 `APP_ORIGIN`）でない接続と、Origin のない接続は拒みます（`OriginValidator`）。`ALLOWED_HOSTS` は CloudFront が ALB に送るときの Host（ALB のホスト）で、画面のオリジンと一致しないので、`AllowedHostsOriginValidator` は使えません。
- ログインしていない接続と、ルームのメンバーでない接続は拒みます。
- つないだ後に資格がなくなった接続は、次のときに閉じます。配信や ping のたびには確かめ直しません。
  - ログアウトしたとき、ルームのメンバーから外されたとき：サーバーが、その利用者の接続を閉じます。Django のシグナル（`user_logged_out`、`Membership` の削除）で知らせます。
  - 接続から1時間たったとき：サーバーが閉じます。セッションの期限切れなど、知らせのない変化は、画面がつなぎ直すときの確認で反映します。

### 接続を保つこと

- 画面は 30 秒ごとに ping を送り、サーバーは pong を返します。ALB のアイドルタイムアウトは 60 秒のままにします。
- 切れたら、画面がつなぎ直します。つなぎ直したら、切れていた間のメッセージを取りこぼさないように、メッセージの一覧を API で取り直します。タスクの入れ替えで接続が切れたときも同じです。

### ElastiCache

- stg と prd に、ElastiCache Serverless（Valkey）を1つずつ置きます。Serverless は複数の AZ に分けて置かれるので、prd にレプリカを足す設定は要りません。
- 時間外も動かしたままにします。料金は stg と prd で月 約 15 USD の見込みです。
- 通信は TLS で暗号化します（Serverless では必須）。受ける通信は、セキュリティグループで ECS のタスクからだけにします。
- 接続先は、ECS のタスクに環境変数で渡します。

### channel layer

Serverless はクラスターモードでしか使えません。クラスターモードでは、1つの命令で扱うキーが同じスロットにないと、命令が拒まれます（CROSSSLOT）。channels_redis の channel layer がクラスターモードで動くかを、次の順に試し、動いたほうを使うと決めていました。

1. channels_redis の標準の channel layer（`RedisChannelLayer`）
2. 1 が動かなければ、Pub/Sub の channel layer（`RedisPubSubChannelLayer`）
3. それでも動かなければ、ノード（cache.t4g.micro、クラスターモードなし）に変え、この ADR を置き換える

試した結果（2026-12-06、channels_redis 4.3.0）：手元の redis-server を、1台ですべてのスロットを持つクラスターモードで動かし、Serverless と同じく CROSSSLOT の決まりが効く形で試しました。

| channel layer | 結果 |
|---|---|
| `RedisChannelLayer` | グループに接続が1つなら動く。グループに別のチャンネルの接続が2つ以上あると、`group_send` が `ClusterCrossSlotError`（Keys in request don't hash to the same slot）で失敗する |
| `RedisPubSubChannelLayer` | 3つの layer、6つの接続のグループへの配信、特定のチャンネルへの送信、40秒何も送らなかった後の配信が、すべて動いた |

この結果から、channel layer は `RedisPubSubChannelLayer` にします。ローカル、E2E、stg、prd で同じものを使います（`backend/config/settings/base.py`）。

- Pub/Sub の配信はキーに残らず、その時点で購読しているタスクにだけ届きます。配信の途中でタスクが止まったときに届かなかったメッセージは、画面がつなぎ直して一覧を取り直すときに埋まります。
- タスクと Valkey の購読の接続が切れてからつなぎ直すまでの間（数秒）の配信も届きません。WebSocket は開いたままなので、画面はつなぎ直さず、届かなかったメッセージは、タブに戻ったとき、WebSocket が切れたとき、接続の寿命（1時間）のどれかで一覧を取り直すまで出ません。ログアウトとメンバーの削除の「接続を閉じる」知らせも同じで、届かなければ、その接続は寿命まで残ります。channels_redis 4.3.0 は、購読の接続が切れたことをアプリに知らせないので、切れたときに WebSocket を閉じてつなぎ直させることはしていません。
- 購読の接続が、相手の応答のないまま切れずに残る（half-open）と、配信が止まったことに気づけません。channels_redis は 0.1 秒の期限で受信を待ち、期限切れを例外にしないので、`socket_timeout` では切れません。そのため、30秒ごとに PING を送り（redis-py の `health_check_interval`）、送ったデータに相手からの確認が 30 秒来なければ OS に接続を切らせます（Linux の `TCP_USER_TIMEOUT`）。切れると channels_redis がつなぎ直して購読し直すので、止まるのは最大で約1分です。手元で Valkey への送信を 120 秒落として試し、この設定がないと 120 秒の間切れないこと、あると約 64 秒で切れ、送信が戻ったあとに購読し直して配信が届くことを確かめました（2026-12-06）。
- Pub/Sub のチャンネルは、Valkey の DB の番号では分かれません。同じ Valkey を使う開発の Django と E2E は、channel layer の `prefix` で分けます。
- 本物の Serverless での動きは、stg に置いた後に確かめます。動かなければ、上の3に進みます。

## 検討した案

### ElastiCache の形と時間外の扱い

| 案 | 月の料金（stg と prd） | 良い点 | 気になる点 |
|---|---|---|---|
| Serverless を動かしたまま（採用） | 約 15 USD | 仕組みを足さない。prd の AZ の障害にも備わる | クラスターモードなので、channels_redis の標準の channel layer は使えない（上の「channel layer」） |
| Serverless を時間外は消す | 約 9.2 USD | 料金が一番安い | 止める機能がないので、消して作り直す仕組み（EventBridge Scheduler と Lambda など）が要る。作り直すと接続先の名前が変わるので、タスクの起動の前に接続先を書き換える必要がある。安くなるのは月 約 5.6 USD |
| ノードを動かしたまま | 約 44 USD（stg 1台、prd はレプリカと2台） | channels_redis がそのまま動く | 料金が Serverless の約3倍 |
| ノードを時間外は消す | 約 27 USD | channels_redis がそのまま動く | 消して作り直す仕組みが要り、作り直しに5〜10分かかる。それでも Serverless を動かしたままより高い |

### ASGI のサーバー

| 案 | 良い点 | 気になる点 |
|---|---|---|
| gunicorn ＋ uvicorn のワーカー（採用） | 今の gunicorn の起動とワーカーの管理を残せる。WebSocket で使われた例が多い | 依存が1つ増える |
| daphne | Django Channels の公式のサーバー | gunicorn の設定を作り直す |
| gunicorn の ASGI の対応 | 依存が増えない | 対応が新しく、Django Channels で使われた例が少ない |

### 接続を保つ方法

| 案 | 良い点 | 気になる点 |
|---|---|---|
| 30 秒ごとの ping（採用） | ALB と CloudFront のどちらのタイムアウトにもかからない。切れたことに早く気づける | 接続ごとに小さな通信が増える |
| ALB のアイドルタイムアウトを延ばす | 画面の作りが簡単 | CloudFront の約 10 分の制限は残る。切れたことに気づくのが遅い |

## 結果

- 良くなること：channel layer の料金が月 約 15 USD で済み、時間外の止め方を作らなくて済みます。prd の ElastiCache は、AZ の障害にも備わります。
- 増えること：channel layer が Pub/Sub なので、配信の途中でタスクが止まったときや、Valkey との接続が一瞬切れたときのメッセージは届きません。画面が一覧を取り直すことで埋めます（上の「channel layer」）。
- 確かめること：
  - stg の Serverless で、`RedisPubSubChannelLayer` の配信が動くこと
  - タスクの入れ替えで接続が切れたあと、画面がつなぎ直してメッセージを取りこぼさないこと
