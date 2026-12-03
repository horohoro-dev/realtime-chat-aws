variable "env" {
  type = string
}

variable "zone_name" {
  type = string
}

variable "records" {
  description = <<-EOT
    ゾーンに作るレコード。キーはレコードを見分けるための名前で、自由に付けてよい（例: api、acm_validation）。
    キーは state のアドレスになるので、一度決めたら変えない（変えると作り直しになる）。
    - 通常のレコード: values（と必要なら ttl）を指定する
    - エイリアスレコード（ALB や CloudFront 向けの A レコード）: alias を指定する（values と ttl は指定しない）
  EOT
  type = map(object({
    name   = string                 # レコード名（FQDN）
    type   = string                 # A、CNAME、TXT など
    values = optional(list(string)) # レコードの値
    ttl    = optional(number, 300)  # 秒。alias の場合は使わない
    alias = optional(object({
      name                   = string # 向き先の DNS 名（ALB や CloudFront のドメイン名）
      zone_id                = string # 向き先のホストゾーン ID
      evaluate_target_health = bool
    }))
  }))
  default = {}

  validation {
    condition     = alltrue([for r in values(var.records) : (r.values == null) != (r.alias == null)])
    error_message = "records の各レコードには、values か alias のどちらか一方だけを指定してください。"
  }
}
