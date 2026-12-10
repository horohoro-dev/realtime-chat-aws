data "aws_caller_identity" "current" {}

# 開発者への通知を Slack に送るトピック。EventBridge のルールから、Step Functions の実行の失敗を受ける。
# 送るのは失敗した実行の名前と状態だけなので、保存時の暗号化はしない。
# EventBridge は、AWS 管理の KMS のキー（alias/aws/sns）で暗号化したトピックには送れない
#trivy:ignore:AWS-0095
resource "aws_sns_topic" "alerts" {
  name = "rc-alerts-${var.env}"
}

# このアカウントの EventBridge のルールだけが送れる。CloudWatch のアラームから送るには、cloudwatch.amazonaws.com の許可が別に要る
resource "aws_sns_topic_policy" "alerts" {
  arn = aws_sns_topic.alerts.arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AllowEventBridgeRulesToPublish"
        Effect    = "Allow"
        Principal = { Service = "events.amazonaws.com" }
        Action    = "sns:Publish"
        Resource  = aws_sns_topic.alerts.arn
        Condition = {
          StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        }
      }
    ]
  })
}
