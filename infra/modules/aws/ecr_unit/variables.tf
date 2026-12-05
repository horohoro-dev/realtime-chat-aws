variable "name" {
  type        = string
  description = "リポジトリの名前"
}

variable "keep_image_count" {
  type        = number
  description = "新しいほうから残すイメージの数。これより古いものはライフサイクルポリシーで消える。動いているタスクのイメージと、戻す先のイメージが残る数にする"
}

variable "image_tag_mutability" {
  type        = string
  description = "IMMUTABLE にすると、同じタグで別のイメージを push できない"
  default     = "IMMUTABLE"
}
