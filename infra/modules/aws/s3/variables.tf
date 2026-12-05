variable "env" {
  type = string
}

variable "frontend_cloudfront_distribution_arn" {
  type        = string
  description = "フロントエンドのバケットのオブジェクトを読ませる CloudFront のディストリビューション"
}
