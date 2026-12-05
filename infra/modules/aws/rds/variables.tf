variable "env" {
  type = string
}

variable "subnet_ids" {
  type        = list(string)
  description = "DB サブネットグループに入れるプライベートサブネット。2つ以上の AZ のものが要る"
}

variable "vpc_id" {
  type = string
}

variable "instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "db_name" {
  type    = string
  default = "realtime_chat"
}

variable "master_username" {
  type    = string
  default = "rc_admin"
}

variable "multi_az" {
  type    = bool
  default = false
}

variable "monitoring_role_arn" {
  type        = string
  description = "拡張モニタリングで RDS が OS の指標を CloudWatch Logs に送るための IAM ロールの ARN"
}
