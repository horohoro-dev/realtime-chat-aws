variable "env" {
  type = string
}

variable "cognito_client_secret" {
  type        = string
  description = "Django が使う Cognito のアプリのクライアントシークレット"
  sensitive   = true
}
