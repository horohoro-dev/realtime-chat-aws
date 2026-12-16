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

/************************************************************
AWS Backup
************************************************************/
output "role_arn_backup" {
  value = try(aws_iam_role.backup[0].arn, null)
}

/************************************************************
EventBridge Scheduler
************************************************************/
output "role_arn_scheduler" {
  value = try(aws_iam_role.scheduler[0].arn, null)
}

/************************************************************
GitHub Actions のデプロイ用のロール
************************************************************/
# GitHub の Secrets の AWS_DEPLOY_ROLE_ARN_<ENV> に入れる値
output "role_arn_github_deploy" {
  value = try(aws_iam_role.github_deploy[0].arn, null)
}

/************************************************************
ECSのタスク
************************************************************/
output "role_arn_ecs_task_execution" {
  value = try(aws_iam_role.ecs_task_execution[0].arn, null)
}

output "role_arn_ecs_task_execution_db_migrator" {
  value = try(aws_iam_role.ecs_task_execution_db_migrator[0].arn, null)
}

output "role_arn_ecs_task_api" {
  value = try(aws_iam_role.ecs_task_api[0].arn, null)
}

output "role_arn_github_image_source" {
  value = try(aws_iam_role.github_image_source[0].arn, null)
}

/************************************************************
GuardDuty の S3 のマルウェア検査
************************************************************/
# GuardDuty は保護の計画を作るときにロールの権限を確かめるので、権限を付けてから ARN を渡す
output "role_arn_malware_protection" {
  value      = try(aws_iam_role.malware_protection[0].arn, null)
  depends_on = [aws_iam_role_policy.malware_protection]
}

/************************************************************
添付の処理のステートマシン
************************************************************/
output "role_arn_attachments_state_machine" {
  value      = try(aws_iam_role.attachments_state_machine[0].arn, null)
  depends_on = [aws_iam_role_policy.attachments_state_machine]
}

/************************************************************
Step Functions から呼ぶ添付の処理の Lambda
************************************************************/
output "role_arn_attachments_processing" {
  value      = try(aws_iam_role.attachments_processing[0].arn, null)
  depends_on = [aws_iam_role_policy.attachments_processing]
}

# VPC の中の Lambda は、作るときに実行ロールの ENI の権限を確かめるので、権限を付けてから ARN を渡す
output "role_arn_attachments_notify_result" {
  value      = try(aws_iam_role.attachments_notify_result[0].arn, null)
  depends_on = [aws_iam_role_policy_attachment.attachments_notify_result, aws_iam_role_policy.attachments_notify_result]
}

output "role_arn_attachments_scan_result" {
  value      = try(aws_iam_role.attachments_scan_result[0].arn, null)
  depends_on = [aws_iam_role_policy_attachment.attachments_scan_result, aws_iam_role_policy.attachments_scan_result]
}

output "role_arn_compress_video" {
  value      = try(aws_iam_role.compress_video[0].arn, null)
  depends_on = [aws_iam_role_policy.compress_video]
}

/************************************************************
プロフィール画像を作る Lambda
************************************************************/
output "role_arn_avatar_image" {
  value      = try(aws_iam_role.avatar_image[0].arn, null)
  depends_on = [aws_iam_role_policy.avatar_image]
}

output "role_arn_chatbot" {
  value = try(aws_iam_role.chatbot[0].arn, null)
}
