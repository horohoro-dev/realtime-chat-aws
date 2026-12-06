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
