/************************************************************
hcp-terraform-plan
************************************************************/
# ワークスペースの環境変数 TFC_AWS_PLAN_ROLE_ARN に入れる値
output "role_arn_hcp_terraform_plan" {
  value = aws_iam_role.hcp_terraform_plan.arn
}

/************************************************************
hcp-terraform-apply
************************************************************/
# ワークスペースの環境変数 TFC_AWS_APPLY_ROLE_ARN に入れる値
output "role_arn_hcp_terraform_apply" {
  value = aws_iam_role.hcp_terraform_apply.arn
}

/************************************************************
NATインスタンス
************************************************************/
output "instance_profile_rc_nat" {
  value = aws_iam_instance_profile.rc_nat.name
}

/************************************************************
RDSの拡張モニタリング
************************************************************/
output "role_arn_rds_monitoring" {
  value = aws_iam_role.rds_monitoring.arn
}
