variable "env" {
  type = string
}

variable "subnet_ids" {
  type        = list(string)
  description = "DB サブネットグループに入れるプライベートサブネット。2つ以上の AZ のものが要る"
}

variable "vpc_id" {
  type = string
}

variable "instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "db_name" {
  type    = string
  default = "realtime_chat"
}

variable "master_username" {
  type    = string
  default = "rc_admin"
}

variable "multi_az" {
  type    = bool
  default = false
}
