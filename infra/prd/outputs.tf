output "role_arn_terraform_plan" {
  value = module.iam_role.role_arn_terraform_plan
}

output "role_arn_terraform_apply" {
  value = module.iam_role.role_arn_terraform_apply
}

output "name_servers_realtime_chat" {
  value = module.route53.name_servers_realtime_chat
}
