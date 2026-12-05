variable "env" {
  type = string
}

variable "keep_image_count" {
  type        = number
  description = "リポジトリごとに、新しいほうから残すイメージの数"
}

variable "keep_deployed_image_count" {
  type        = number
  description = "リポジトリごとに、デプロイしたイメージ（deployed- のタグ）を新しいほうから残す数"
}
