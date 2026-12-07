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

# true のときだけ、ElastiCache（WebSocket の配信に使う Valkey）の SG と、API のタスクからの通信の許可を作る
variable "elasticache_enabled" {
  type    = bool
  default = false

  validation {
    condition     = !var.elasticache_enabled || var.app_enabled
    error_message = "elasticache_enabled を true にするときは、app_enabled も true にする（ElastiCache は API のタスクの SG からだけ受ける）。"
  }
}

# true のときだけ、添付の処理の結果を API に知らせる Lambda の SG と、その SG から ALB への HTTPS の許可を作る
variable "notify_result_enabled" {
  type    = bool
  default = false

  validation {
    condition     = !var.notify_result_enabled || var.app_enabled
    error_message = "notify_result_enabled を true にするときは、app_enabled も true にする（Lambda は ALB に送る）。"
  }
}

# true のときだけ、添付の動画を圧縮する ECS のタスクの SG を作る
variable "compress_video_enabled" {
  type    = bool
  default = false
}
