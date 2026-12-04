# ワークスペースの環境変数 TFC_AWS_PLAN_ROLE_ARN に入れる値
output "role_arn_plan" {
  value = aws_iam_role.plan.arn
}

# ワークスペースの環境変数 TFC_AWS_APPLY_ROLE_ARN に入れる値
output "role_arn_apply" {
  value = aws_iam_role.apply.arn
}
