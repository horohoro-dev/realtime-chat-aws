variable "env" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "s3_route_table_ids" {
  description = "S3 のゲートウェイエンドポイントへの経路を足すルートテーブルの ID"
  type        = list(string)
}
