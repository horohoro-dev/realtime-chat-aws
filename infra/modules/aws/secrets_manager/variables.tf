variable "env" {
  type = string
}

variable "cognito_client_secret" {
  type        = string
  description = "Django が使う Cognito のアプリのクライアントシークレット"
  sensitive   = true
}

# true のときだけ、API の内部向けの入口のトークンを作る
variable "internal_token_enabled" {
  type    = bool
  default = false
}
