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

# CloudFront が VPC オリジンを作るときに VPC に作る SG（CloudFront-VPCOrigins-Service-SG）。ALB はこの SG からだけ受ける
variable "cloudfront_vpc_origin_security_group_id" {
  type    = string
  default = null
}
