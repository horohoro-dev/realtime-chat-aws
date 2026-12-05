variable "env" {
  type = string
}

variable "keep_image_count" {
  type        = number
  description = "リポジトリごとに、新しいほうから残すイメージの数"
}
