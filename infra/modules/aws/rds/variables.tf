variable "env" {
  type = string
}

variable "subnet_ids" {
  type        = list(string)
  description = "DB サブネットグループに入れるプライベートサブネット。2つ以上の AZ のものが要る"
}

variable "security_group_ids" {
  type = list(string)
}

variable "db_name" {
  type    = string
  default = "realtime_chat"
}

variable "master_username" {
  type    = string
  default = "rc_admin"
}

variable "instance_class" {
  type = string
}

variable "multi_az" {
  type = bool
}

variable "allocated_storage" {
  type        = number
  description = "最初に割り当てるストレージ（GB）"
}

variable "max_allocated_storage" {
  type        = number
  description = "ストレージの自動拡張の上限（GB）。allocated_storage と同じ値にすると自動拡張しない"
}

variable "backup_retention_period" {
  type        = number
  description = "自動バックアップを残す日数。0 にすると自動バックアップを取らない"
}

variable "backup_window" {
  type        = string
  description = "自動バックアップを取る時間帯（UTC、hh24:mi-hh24:mi）。maintenance_window と重ねない"
}

variable "maintenance_window" {
  type        = string
  description = "メンテナンスの時間帯（UTC、ddd:hh24:mi-ddd:hh24:mi）"
}

variable "performance_insights_retention_period" {
  type        = number
  description = "Performance Insights のデータを残す日数。0 にすると Performance Insights を使わない。7日までは無料"

  validation {
    condition     = var.performance_insights_retention_period == 0 || var.performance_insights_retention_period == 7 || var.performance_insights_retention_period == 731 || (var.performance_insights_retention_period % 31 == 0 && var.performance_insights_retention_period <= 713)
    error_message = "0、7、31 の倍数（713 まで）、731 のどれかにする"
  }
}

variable "monitoring_interval" {
  type        = number
  description = "拡張モニタリングで OS の指標を取る間隔（秒）。0 にすると拡張モニタリングを使わない"

  validation {
    condition     = contains([0, 1, 5, 10, 15, 30, 60], var.monitoring_interval)
    error_message = "0、1、5、10、15、30、60 のどれかにする"
  }
}

variable "monitoring_role_arn" {
  type        = string
  description = "拡張モニタリングで RDS が OS の指標を CloudWatch Logs に送るための IAM ロールの ARN。monitoring_interval が 0 のときは使わない"
  default     = null
}

variable "deletion_protection" {
  type = bool
}
