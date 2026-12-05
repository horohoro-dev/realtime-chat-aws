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
