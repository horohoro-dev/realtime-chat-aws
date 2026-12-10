variable "env" {
  type = string
}

# GuardDuty の S3 のマルウェア検査が、オブジェクトを読んでタグを付けるときに使うロール
variable "role_arn" {
  type = string
}

variable "s3_buckets" {
  description = "用途の名前（例：attachments）をキーにした、マルウェア検査をするバケットと、検査するオブジェクトのキーの接頭辞"
  type = map(object({
    bucket_name     = string
    object_prefixes = list(string)
  }))
}
