# Slack への通知をつなぐ

作成日：2026-12-08

AWS からの開発者への通知を、Slack のチャンネルに届ける設定の手順です。Slack のワークスペースを AWS につなぐ操作は、Terraform ではできないので、最初の1回だけ人がコンソールで行います。

通知の方針は、[構成の全体像](../design/architecture.md)の 3.9 と、[Step 6 の設計](../design/step6-attachments.md)の 6.6 にあります。

## 1. 通知の流れ

| もの | 名前 | コード |
|---|---|---|
| EventBridge のルール | `rc-attachments-failed-<env>`。ステートマシン `rc-attachments-<env>` の実行が `FAILED`、`TIMED_OUT`、`ABORTED` になったものを受ける | `infra/modules/aws/eventbridge` |
| SNS のトピック | `rc-alerts-<env>`。Step 7 の CloudWatch のアラームもここに送る | `infra/modules/aws/sns` |
| Slack のチャンネルの設定 | `rc-alerts-<env>`（Amazon Q Developer in chat applications、旧 AWS Chatbot）。リージョンは us-east-2 | `infra/modules/aws/chatbot` |
| チャンネルの設定が引き受けるロール | `rc-chatbot-<env>`。権限のポリシーはなく、ガードレールは `CloudWatchReadOnlyAccess` | `infra/modules/aws/iam_role` |

Slack のワークスペースとチャンネルの ID が HCP Terraform の変数に入るまで、チャンネルの設定は作られません。EventBridge のルールと SNS のトピックは先にできますが、その間の通知はどこにも届きません。

## 2. 人が先に行う作業

環境（stg、prd）ごとに行います。ワークスペースをつなぐのは、AWS のアカウントごとに1回です。

1. Slack で、通知を受けるチャンネルを決めます（例：`#rc-alerts-stg`）。非公開のチャンネルなら、あとで `/invite @Amazon Q` でアプリを招きます。
2. 対象のアカウントの AWS のコンソールで、Amazon Q Developer in chat applications を開きます（コンソールはバージニア北部ではなく、オハイオ（us-east-2）で開きます）。
3. 「チャットクライアントを設定」で Slack を選び、Slack の画面でワークスペースへのアクセスを許可します。
4. つないだワークスペースの画面に出る「ワークスペース ID」（`T` から始まる）を控えます。チャンネルの設定は、ここでは作りません。Terraform が作ります。
5. Slack でチャンネルの名前を右クリックし、「チャンネル詳細を表示」の一番下にある「チャンネル ID」（`C` から始まる）を控えます。
6. HCP Terraform のワークスペース（`realtime-chat-<env>`）の Variables に、Terraform の変数（Category が Terraform variable）を2つ足します。

   | Key | Value |
   |---|---|
   | `slack_team_id` | 4 のワークスペース ID |
   | `slack_channel_id` | 5 のチャンネル ID |

   ID は秘密の値ではありませんが、公開のリポジトリには書きません。Sensitive は付けなくてかまいません。

7. 次の plan に `module.chatbot[0].aws_chatbot_slack_channel_configuration.alerts` が出ることを確かめ、apply します。

## 3. 届くことを確かめる

1. stg の画面で、拡張子を `.png` にしたテキストのファイルを添付して送ります。
2. Step Functions の実行が `FailExecution` で失敗し、1分ほどで Slack のチャンネルに通知が届くことを確かめます。

届かないときは、次を順に見ます。

- EventBridge のルール `rc-attachments-failed-<env>` の「モニタリング」で、ルールに一致した数（MatchedEvents）と、送れなかった数（FailedInvocations）を見ます。
- SNS のトピック `rc-alerts-<env>` の「サブスクリプション」に、Amazon Q Developer の HTTPS の購読があり、状態が「確認済み」かを見ます。
- 非公開のチャンネルなら、Slack のチャンネルに Amazon Q のアプリが入っているかを見ます。
