variable "env" {
  type = string
}

# ロールを引き受けられるリポジトリ（owner/repo）
variable "github_repository" {
  type = string
}

# GitHub のオーナーとリポジトリの ID。API の repos/<owner>/<repo> の .owner.id と .id で分かる
variable "github_owner_id" {
  type = number
}

variable "github_repository_id" {
  type = number
}

# マージのあとに plan を動かすブランチ
variable "github_branch" {
  type = string
}

variable "tfstate_bucket" {
  type = string
}

# ロックファイルは、このキーに .tflock を付けた名前になる
variable "tfstate_key" {
  type = string
}

# CI のログと tfplan を置く S3 バケット
variable "ci_bucket_arn" {
  type = string
}
