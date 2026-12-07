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

output "api_id" {
  value = try(aws_security_group.api[0].id, null)
}

output "db_migrator_id" {
  value = try(aws_security_group.db_migrator[0].id, null)
}

output "rds_id" {
  value = try(aws_security_group.rds[0].id, null)
}

# elasticache_enabled が false のときは null
output "elasticache_id" {
  value = try(aws_security_group.elasticache[0].id, null)
}

# notify_result_enabled が false のときは null
output "notify_result_id" {
  value = try(aws_security_group.notify_result[0].id, null)
}

# compress_video_enabled が false のときは null
output "compress_video_id" {
  value = try(aws_security_group.compress_video[0].id, null)
}
