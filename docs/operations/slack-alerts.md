# Slackへの通知をつなぐ

作成日：2026-12-08

AWSからの開発者への通知を、Slackのチャンネルに届ける設定の手順です。SlackのワークスペースをAWSにつなぐ操作はTerraformではできないので、最初の1回だけ人がコンソールで行います。

通知の方針は[構成の全体像](../design/architecture.md)の3.9と、[Step 6の設計](../design/step6-attachments.md)の6.6にあります。

## 1. 通知の流れ

| もの | 名前 | コード |
|---|---|---|
| EventBridgeのルール | `rc-attachments-failed-<env>`。ステートマシン`rc-attachments-<env>`の実行が`FAILED`、`TIMED_OUT`、`ABORTED`になったものを受ける | `infra/modules/aws/eventbridge` |
| SNSのトピック | `rc-alerts-<env>`。Step 7のCloudWatchのアラームもここに送る | `infra/modules/aws/sns` |
| Slackのチャンネルの設定 | `rc-alerts-<env>`（Amazon Q Developer in chat applications、旧AWS Chatbot）。リージョンはus-east-2 | `infra/modules/aws/chatbot` |
| チャンネルの設定が引き受けるロール | `rc-chatbot-<env>`。権限のポリシーはなく、ガードレールは`CloudWatchReadOnlyAccess` | `infra/modules/aws/iam_role` |

SlackのワークスペースとチャンネルのIDがSSMパラメータストアに入るまで、チャンネルの設定は作られません。EventBridgeのルールとSNSのトピックは先にできますが、その間の通知はどこにも届きません。

## 2. 人が先に行う作業

環境（stg、prd）ごとに行います。ワークスペースをつなぐのはAWSのアカウントごとに1回です。

1. Slackで通知を受けるチャンネルを決めます（例：`#rc-alerts-stg`）。非公開のチャンネルなら、あとで`/invite @Amazon Q`でアプリを招きます。
2. 対象のアカウントのAWSのコンソールで、Amazon Q Developer in chat applicationsを開きます。
3. 「チャットクライアントを設定」でSlackを選び、Slackの画面でワークスペースへのアクセスを許可します。
4. つないだワークスペースの画面に出る「ワークスペースID」（`T`から始まる）を控えます。チャンネルの設定はここでは作りません。Terraformが作ります。
5. Slackでチャンネルの名前を右クリックし、「チャンネル詳細を表示」の一番下にある「チャンネルID」（`C`から始まる）を控えます。
6. 対象のアカウントの東京リージョン（ap-northeast-1）のSystems Managerのパラメータストアに、パラメータを2つ作ります。利用枠は標準、データ型はtextです。

   | 名前 | 種類 | 値 |
   |---|---|---|
   | `/realtime-chat/terraform/slack-team-id` | String | 4のワークスペースID |
   | `/realtime-chat/terraform/slack-channel-id` | String | 5のチャンネルID |

   IDは秘密の値ではありませんが、公開のリポジトリには書きません。

7. 次のplanに`module.chatbot[0].aws_chatbot_slack_channel_configuration.alerts`が出ることを確かめ、applyします。

## 3. 届くことを確かめる

1. stgの画面で、拡張子を`.png`にしたテキストのファイルを添付して送ります。
2. Step Functionsの実行が`FailExecution`で失敗し、1分ほどでSlackのチャンネルに通知が届くことを確かめます。

届かないときは、次を順に見ます。

- EventBridgeのルール`rc-attachments-failed-<env>`の「モニタリング」で、ルールに一致した数（MatchedEvents）と、送れなかった数（FailedInvocations）を見ます。
- SNSのトピック`rc-alerts-<env>`の「サブスクリプション」に、Amazon Q DeveloperのHTTPSの購読があり、状態が「確認済み」かを見ます。
- 非公開のチャンネルなら、SlackのチャンネルにAmazon Qのアプリが入っているかを見ます。
