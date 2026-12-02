/************************************************************
terraform-plan
************************************************************/
output "role_arn_terraform_plan" {
  value = aws_iam_role.terraform_plan.arn
}

/************************************************************
terraform-apply
************************************************************/
output "role_arn_terraform_apply" {
  value = aws_iam_role.terraform_apply.arn
}
