output "malware_protection_plan_arns" {
  description = "用途の名前をキーにした、マルウェア検査の保護の計画の ARN"
  value       = { for name, plan in aws_guardduty_malware_protection_plan.s3 : name => plan.arn }
}
