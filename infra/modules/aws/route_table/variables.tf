variable "env" {
  type = string
}

variable "vpc_id" {
  type = string
}

variable "internet_gateway_id" {
  type = string
}

variable "public_subnet_ids" {
  description = "AZ の名前（1a、1c）をキーにした、パブリックサブネットの ID"
  type        = map(string)
}

variable "private_subnet_ids" {
  description = "AZ の名前（1a、1c）をキーにした、プライベートサブネットの ID。AZ ごとにルートテーブルを1つ作る"
  type        = map(string)

  validation {
    condition     = contains(keys(var.private_subnet_ids), "1a")
    error_message = "1a のルートテーブルを VPC のメインにするため、private_subnet_ids には 1a を含めてください。"
  }
}

variable "nat_network_interface_ids" {
  description = "AZ の名前をキーにした、NAT インスタンスのネットワークインターフェースの ID。キーのある AZ のプライベートのルートテーブルに、0.0.0.0/0 の経路を作る"
  type        = map(string)
  default     = {}
}
