variable "env" {
  type = string
}

# 実行の失敗を通知する、添付ファイルを処理するステートマシン
variable "attachments_state_machine_arn" {
  type = string
}

# 失敗を送る SNS のトピック
variable "alerts_topic_arn" {
  type = string
}
