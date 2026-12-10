variable "env" {
  type = string
}

# 定義の中の Lambda の ARN を組み立てるのに使う
variable "account_id" {
  type = string
}

# ステートマシンの実行ロール
variable "role_arn" {
  type = string
}
