variable "env" {
  type = string
}

# AWS Backup がバックアップを取るときに引き受けるロール（iam_role の role_arn_backup）
variable "role_arn" {
  type = string
}

variable "rds_instance_arns" {
  type        = list(string)
  description = "バックアップを取る RDS のインスタンスの ARN"
}

variable "schedule" {
  type = object({
    # バックアップを始める時刻の cron 式（cron(分 時 日 月 曜日 年)）。時刻は timezone で読む
    expression = string
    timezone   = string
    # 始める時刻から、ジョブを始めなければならない時間（分）。過ぎるとジョブは失敗する
    start_window = number
    # 始める時刻から、ジョブを終えなければならない時間（分）
    completion_window = number
  })
}

variable "delete_after_days" {
  type        = number
  description = "復旧ポイント（バックアップ）を残す日数"
}

variable "vault_lock" {
  type = object({
    # 計画が残す日数がこの範囲を外れると、バックアップのジョブは失敗する
    min_retention_days = number
    max_retention_days = number
  })
  description = "ボールトのロック（ガバナンスモード）。null のときはロックしない"
  default     = null
}
