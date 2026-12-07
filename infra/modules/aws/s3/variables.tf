variable "env" {
  type = string
}

variable "frontend_cloudfront_distribution_arn" {
  type        = string
  description = "フロントエンドのバケットのオブジェクトを読ませる CloudFront のディストリビューション"
}

# null のときは、添付ファイルのバケットを作らない
variable "attachments" {
  type = object({
    # 署名付き POST でのアップロードを許す、画面のオリジン（https://<ホスト>）
    allowed_origins = list(string)
    # オブジェクトを作ってから消すまでの日数
    expiration_days = number
  })
  default = null
}
