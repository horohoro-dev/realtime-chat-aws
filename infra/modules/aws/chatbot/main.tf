# Amazon Q Developer in chat applications（旧 AWS Chatbot）の API は、us-east-2、us-west-2、eu-west-1、ap-southeast-1 にしかない。
# どのリージョンの SNS のトピックも購読できる
resource "aws_chatbot_slack_channel_configuration" "alerts" {
  region             = "us-east-2"
  configuration_name = "rc-alerts-${var.env}"
  iam_role_arn       = var.role_arn
  slack_team_id      = var.slack_team_id
  slack_channel_id   = var.slack_channel_id
  sns_topic_arns     = var.sns_topic_arns
  # 通知を受けるだけで、チャンネルからコマンドは動かさない。ガードレールで CloudWatch の読み取りだけに限る
  guardrail_policy_arns       = ["arn:aws:iam::aws:policy/CloudWatchReadOnlyAccess"]
  user_authorization_required = false
  logging_level               = "ERROR"
}
