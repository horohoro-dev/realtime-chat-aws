variable "env" {
  type = string
}

variable "domain_name" {
  type        = string
  description = "画面と API を配信するドメイン名（ディストリビューションの別名）"
}

variable "certificate_arn" {
  type        = string
  description = "domain_name を含む ACM の証明書。us-east-1 のもの"
}

variable "frontend_bucket_regional_domain_name" {
  type        = string
  description = "画面のファイルを置いた S3 のバケットの、リージョンを含むドメイン名"
}

variable "maintenance_page_path" {
  type        = string
  description = "API が止まっているときに返す、画面のバケットのページのパス（frontend/public/ のファイル）"
  default     = "/maintenance.html"
}

variable "api_origin_domain_name" {
  type        = string
  description = "/api/* を送る ALB のドメイン名。ALB の証明書に含まれる名前にする"
}

variable "api_alb_arn" {
  type        = string
  description = "/api/* を送る内部向けの ALB の ARN"
}

variable "vpc_id" {
  type        = string
  description = "ALB を置いた VPC"
}

variable "web_acl_arn" {
  type        = string
  description = "ディストリビューションに付ける WAF の Web ACL（us-east-1、CLOUDFRONT のスコープ）の ARN"
}

variable "websocket_enabled" {
  type        = bool
  description = "true のとき、/ws/* を /api/* と同じ ALB に送る"
  default     = false
}
