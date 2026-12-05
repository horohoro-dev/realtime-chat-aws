variable "env" {
  type = string
}

variable "keep_image_count" {
  type        = number
  description = "リポジトリごとに、すべてのイメージ（デプロイしたイメージを含む）を新しいほうから数えて残す数。デプロイしたイメージは、この数を超えても keep_deployed_image_count の数までは消えない"
}

variable "keep_deployed_image_count" {
  type        = number
  description = "リポジトリごとに、デプロイしたイメージ（deployed- のタグ）を新しいほうから残す数"
}
