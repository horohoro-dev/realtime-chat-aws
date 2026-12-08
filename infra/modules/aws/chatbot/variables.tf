variable "env" {
  type = string
}

# Amazon Q Developer in chat applications が引き受けるロール
variable "role_arn" {
  type = string
}

# AWS のコンソールで Amazon Q Developer in chat applications につないだ Slack のワークスペースの ID（T から始まる）
variable "slack_team_id" {
  type = string
}

# 通知を送る Slack のチャンネルの ID（C から始まる）
variable "slack_channel_id" {
  type = string
}

# 購読する SNS のトピック
variable "sns_topic_arns" {
  type = list(string)
}
