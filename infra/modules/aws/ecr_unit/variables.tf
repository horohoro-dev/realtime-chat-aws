variable "name" {
  type        = string
  description = "リポジトリの名前"
}

variable "keep_image_count" {
  type        = number
  description = "残すイメージの数。これより古いものはライフサイクルポリシーで消える。動いているタスクのイメージが消えないよう、デプロイの回数に余裕を持たせる"
  default     = 30
}

variable "image_tag_mutability" {
  type        = string
  description = "IMMUTABLE にすると、同じタグで別のイメージを push できない"
  default     = "IMMUTABLE"
}
