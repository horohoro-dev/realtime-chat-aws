variable "env" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "subnet_ids" {
  type        = list(string)
  description = "ALB を置くプライベートサブネット。2つ以上の AZ のものが要る"
}

variable "security_group_ids" {
  type = list(string)
}

variable "certificate_arn" {
  type        = string
  description = "HTTPS のリスナーに付ける ACM の証明書（ALB と同じリージョン）"
}
