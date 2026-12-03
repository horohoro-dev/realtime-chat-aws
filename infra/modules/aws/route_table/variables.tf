variable "env" {
  type = string
}
variable "vpc_id" {
  type = string
}
variable "internet_gateway_id" {
  type = string
}
variable "nat_network_interface_id" {
  type    = string
  default = null
}
variable "private_subnet_ids" {
  type = list(string)
}
variable "public_subnet_ids" {
  type = list(string)
}
