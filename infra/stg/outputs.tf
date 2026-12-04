output "role_arn_terraform_plan" {
  value = module.iam_role.role_arn_terraform_plan
}

output "role_arn_terraform_apply" {
  value = module.iam_role.role_arn_terraform_apply
}

output "role_arn_hcp_terraform_plan" {
  value = module.iam_role.role_arn_hcp_terraform_plan
}

output "role_arn_hcp_terraform_apply" {
  value = module.iam_role.role_arn_hcp_terraform_apply
}

output "name_servers_realtime_chat" {
  value = module.route53.name_servers_realtime_chat
}

output "certificate_arn_alb" {
  value = module.acm_ap_northeast_1.arn
}

output "certificate_arn_cloudfront" {
  value = module.acm_us_east_1.arn
}
