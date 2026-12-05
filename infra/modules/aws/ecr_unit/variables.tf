variable "name" {
  type        = string
  description = "リポジトリの名前"
}

variable "keep_image_count" {
  type        = number
  description = "すべてのイメージ（デプロイしたイメージとタグのないイメージを含む）を新しいほうから数えて残す数。これより古いものは、デプロイしたイメージを除いて、ライフサイクルポリシーで消える"
}

variable "keep_deployed_image_count" {
  type        = number
  description = "デプロイしたイメージ（タグが deployed_tag_prefix から始まるもの）を、新しいほうから残す数。この数のイメージは keep_image_count のルールでは消えない"
}

variable "deployed_tag_prefix" {
  type        = string
  description = "デプロイしたイメージに付けるタグの接頭辞。デプロイのワークフローが付ける"
  default     = "deployed-"
}

variable "image_tag_mutability" {
  type        = string
  description = "IMMUTABLE にすると、同じタグで別のイメージを push できない"
  default     = "IMMUTABLE"
}
