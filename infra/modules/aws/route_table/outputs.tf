output "id_public" {
  value = aws_route_table.public.id
}

output "ids_private" {
  description = "AZ の名前をキーにした、プライベートのルートテーブルの ID"
  value       = { for az, rt in aws_route_table.private : az => rt.id }
}
