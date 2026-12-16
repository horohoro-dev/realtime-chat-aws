variable "env" {
  type = string
}

variable "ecspresso" {
  type        = map(string)
  description = "ecspresso が読む値。キーがパラメーターの名前の末尾になる。秘密の値は入れない（Secrets Manager の ARN を入れる）"
}

variable "frontend" {
  type        = map(string)
  description = "フロントエンドのデプロイが読む値（配置先のバケット、キャッシュを消すディストリビューション）。キーがパラメーターの名前の末尾になる"
  default     = {}
}

variable "lambroll" {
  type        = map(string)
  description = "lambroll が読む Lambda の関数の設定の値。キーがパラメーターの名前の末尾になる（例：notify-result/subnet-ids）。秘密の値は入れない（Secrets Manager の ARN を入れる）"
  default     = {}
}
