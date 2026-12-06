# CloudFront のディストリビューションの web_acl_id に入れる値
output "web_acl_arn" {
  value = aws_wafv2_web_acl.main.arn
}

output "log_group_name" {
  value = aws_cloudwatch_log_group.waf.name
}
