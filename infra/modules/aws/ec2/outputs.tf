output "primary_network_interface_id_nat_1a" {
  value = aws_instance.nat_1a.primary_network_interface_id
}
output "nat_1a_id" {
  value = aws_instance.nat_1a.id
}

output "nat_1a_arn" {
  value = aws_instance.nat_1a.arn
}

# 1c に NAT インスタンスを置かないときは null
output "primary_network_interface_id_nat_1c" {
  value = try(aws_instance.nat_1c[0].primary_network_interface_id, null)
}

output "nat_1c_id" {
  value = try(aws_instance.nat_1c[0].id, null)
}

output "nat_1c_arn" {
  value = try(aws_instance.nat_1c[0].arn, null)
}
