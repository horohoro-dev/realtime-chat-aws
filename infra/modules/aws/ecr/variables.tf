variable "name" {
  type        = string
  description = "リポジトリの名前。mk/aws.mk の IMAGE_REPOSITORY_URI と同じ rc-<サービス>-<env> にする"
}

variable "keep_image_count" {
  type        = number
  description = "残すイメージの数。これより古いものはライフサイクルポリシーで消える。動いているタスクのイメージが消えないよう、デプロイの回数に余裕を持たせる"
}
