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

output "rds_endpoint" {
  value = module.rds.endpoint
}

output "rds_db_name" {
  value = module.rds.db_name
}

output "rds_master_user_secret_arn" {
  value = module.rds.master_user_secret_arn
}

output "rds_security_group_id" {
  value = module.security_group.rds_id
}

# リポジトリの Secrets の AWS_DEPLOY_ROLE_ARN_STG に入れる値
output "role_arn_github_deploy" {
  value = module.iam_role.role_arn_github_deploy
}

# GitHub の Environment prd の Secrets の AWS_IMAGE_SOURCE_ROLE_ARN_STG に入れる値
output "role_arn_github_image_source" {
  value = module.iam_role.role_arn_github_image_source
}

output "ecr_repository_url_backend" {
  value = module.ecr.repository_url_backend
}

output "cognito_user_pool_id" {
  value = module.cognito.user_pool_id
}

/************************************************************
添付の動画を圧縮する ECS のタスク
************************************************************/
# Step Functions の ecs:runTask.sync の NetworkConfiguration に渡す値
output "compress_video_subnet_ids" {
  value = values(local.private_subnet_ids)
}

output "compress_video_security_group_id" {
  value = module.security_group.compress_video_id
}

output "ecs_cluster_arn" {
  value = module.ecs.cluster_arn
}

# ContainerOverrides で環境変数を渡すコンテナの名前。backend/ecspresso/compress-video/stg/ecs-task-def.json と合わせる
output "compress_video_container_name" {
  value = local.ecs.container_name_compress_video
}
