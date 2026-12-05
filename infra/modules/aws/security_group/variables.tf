variable "env" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "private_subnet_cidr_blocks" {
  type = list(string)
}

# true のときだけ、アプリ（ALB、ECS のバックエンドのタスク、RDS）の SG を作る
variable "app_enabled" {
  type    = bool
  default = false
}
