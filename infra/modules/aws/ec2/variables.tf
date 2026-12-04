variable "env" {
  type = string
}

variable "public_subnet_id" {
  type = string
}

variable "nat_1a" {
  type = object({
    # デフォルト値は、Amazon Linux 2023 kernel-6.18のAMI ID
    ami_id               = optional(string, "ami-05c1f9282f274dd9a")
    iam_instance_profile = string
    security_group_id    = string
  })
}
