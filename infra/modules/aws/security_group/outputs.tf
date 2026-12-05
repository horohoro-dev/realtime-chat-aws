/************************************************************
NATインスタンスのSG
************************************************************/
output "nat_id" {
  value = aws_security_group.nat.id
}

/************************************************************
アプリのSG（app_enabled が false のときは null）
************************************************************/
output "alb_id" {
  value = try(aws_security_group.alb[0].id, null)
}

output "backend_id" {
  value = try(aws_security_group.backend[0].id, null)
}

output "rds_id" {
  value = try(aws_security_group.rds[0].id, null)
}
