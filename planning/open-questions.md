# まだ決めていないこと

作成日：2026-11-25
更新日：2026-12-14

決めたら、決めた内容と理由を`docs/`の該当の文書かADRに書き、未決定の表から消します。

## 1. 決めたこと

- Q1：リアルタイム通信の方式 → ECS＋Django Channels＋ElastiCache（2026-11-25。`docs/adr/0001-realtime-websocket-elasticache.md`）
- Q2：AWSアカウントの分け方 → management、security、log-archive、stg、prdの5アカウント（2026-11-25。`docs/design/architecture.md`の3.10）
- Q3：prdのRDSをマルチAZにするか → マルチAZにする。予算を理由に省かず、FISでフェイルオーバーを試す（2026-11-25。`docs/design/architecture.md`の3.6）
- Q4：月額の予算の上限 → 上限は細かく決めない。夜間と休日はEventBridge Schedulerで止めて料金を抑える（2026-11-25。`docs/design/architecture.md`の4章）
- Q5：独自ドメイン → Route 53で登録したドメインを使う（2026-12-03。`docs/design/architecture.md`の3.10）
- Q6：Slackのワークスペース → 自分用に作り、AWSからの通知をAmazon Q Developer in chat applicationsで送る（Step 6。`docs/operations/slack-alerts.md`）
- Q7：リポジトリ名 → `realtime-chat-aws`。名前だけで「AWS上のリアルタイムチャット」と分かるため（2026-11-25）
- Q9：仮のログイン（`/api/auth/`）と管理画面（`/admin/`）のstgとprdでの扱い → stgとprdのURLに含めない。ログインはCognitoに任せ、AWS上のデータはECS Execで扱う（2026-11-30。`docs/design/architecture.md`の3.7）

## 2. 未決定

| 番号 | 論点 | 選択肢 | 判断の材料 | 決める時期 |
|---|---|---|---|---|
| Q8 | アイコン画像をやるか | やる、やらない | インフラはほぼ変わらない。Step 9の後の余力で決める | Step 9の後 |
