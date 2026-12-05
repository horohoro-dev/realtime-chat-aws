variable "env" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "private_subnet_ids" {
  type        = map(string)
  description = "タスクを置くプライベートサブネット。キーは 1a と 1c"
}

variable "alb_security_group_id" {
  type = string
}

variable "target_group_arn_backend" {
  type = string
}

variable "ecr_repository_url_backend" {
  type = string
}

variable "rds_security_group_id" {
  type = string
}

variable "rds_master_user_secret_arn" {
  type        = string
  description = "RDS が管理するマスターのシークレット。JSON の username と password をタスクに渡す"
}

variable "db_host" {
  type = string
}

variable "db_port" {
  type = number
}

variable "db_name" {
  type = string
}

variable "log_retention_days" {
  type        = number
  description = "タスクのログを CloudWatch Logs に残す日数"
}
