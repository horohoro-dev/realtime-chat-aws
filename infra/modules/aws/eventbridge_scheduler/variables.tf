variable "env" {
  type = string
}

# スケジュールが引き受けるロール（iam_role の role_arn_scheduler）
variable "role_arn" {
  type = string
}

variable "timezone" {
  type    = string
  default = "Asia/Tokyo"
}

# EventBridge Scheduler の cron 式（cron(分 時 日 月 曜日 年)）。時刻は timezone で読む
variable "cron" {
  type = object({
    # ECS のタスク数を 0 にし、RDS と EC2 のインスタンスを止める
    stop = string
    # RDS と EC2 のインスタンスを起動する
    start = string
    # ECS のタスク数を戻す。RDS が起動し終わる時間を空ける
    start_ecs = string
  })
}

variable "ecs" {
  type = object({
    cluster_name  = string
    service_names = list(string)
    # 動かすときのタスク数。backend/ecspresso/ のサービスの定義の desiredCount と合わせる
    desired_count = number
  })
}

variable "rds_instance_identifiers" {
  type = list(string)
}

variable "ec2_instance_ids" {
  type = list(string)
}
