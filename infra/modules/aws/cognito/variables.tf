variable "env" {
  type = string
}

variable "domain_name" {
  type        = string
  description = "マネージドログインのカスタムドメイン（例：auth.stg.example.com）"
}

variable "certificate_arn" {
  type        = string
  description = "domain_name を含む、us-east-1 の ACM の証明書の ARN"
}

variable "zone_id" {
  type        = string
  description = "domain_name の A レコードを作る Route 53 のゾーン"
}

variable "callback_urls" {
  type        = list(string)
  description = "ログインの後に Cognito が認可コードを渡す URL"
}

variable "logout_urls" {
  type        = list(string)
  description = "ログアウトの後に Cognito が画面を移す URL"
}

variable "deletion_protection" {
  type        = bool
  description = "true のとき、利用者のプールを消せないようにする"
}
