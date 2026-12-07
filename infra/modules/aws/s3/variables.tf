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
    # GuardDuty がマルウェアを検査するキーの接頭辞（例：attachments/）。保護の計画の object_prefixes と同じ値を渡す
    scan_prefixes = list(string)
  })
  default = null

  validation {
    condition = var.attachments == null || (
      length(var.attachments.scan_prefixes) > 0 && alltrue([for prefix in var.attachments.scan_prefixes : endswith(prefix, "/")])
    )
    error_message = "attachments.scan_prefixes は1つ以上で、どれも / で終わる。"
  }
}

# GuardDuty の S3 のマルウェア検査が使う IAM ロール。添付ファイルのバケットを作るときは必須。
# iam_role のモジュールのロールの権限がバケットの ARN を使うので、この変数はバケットのポリシーだけで参照する
variable "attachments_malware_protection_role_arn" {
  type    = string
  default = null
}
