variable "name" {
  type        = string
  description = "リポジトリの名前"
}

variable "keep_image_count" {
  type        = number
  description = "新しいほうから残すイメージの数。これより古いものはライフサイクルポリシーで消える。動いているタスクのイメージと、戻す先のイメージが残る数にする"
}

variable "keep_deployed_image_count" {
  type        = number
  description = "デプロイしたイメージ（タグが deployed_tag_prefix から始まるもの）を、新しいほうから残す数。keep_image_count の数とは別に残る"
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
