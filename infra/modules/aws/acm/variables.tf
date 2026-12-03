variable "domain_name" {
  type        = string
  description = "証明書を発行するドメイン名"
}

variable "subject_alternative_names" {
  type        = list(string)
  description = "証明書に含める、domain_name 以外のドメイン名"
  default     = []
}

variable "region" {
  type        = string
  description = "証明書を作成するリージョン。CloudFront と Cognito のカスタムドメインに付ける証明書は us-east-1 にする"
}

variable "zone_id" {
  type        = string
  description = "検証用の CNAME を作る Route 53 のホストゾーンの ID"
}
