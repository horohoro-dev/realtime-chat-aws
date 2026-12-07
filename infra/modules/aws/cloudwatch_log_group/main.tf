/************************************************************
ECSのタスクのログ
************************************************************/
# ロググループの名前は、backend/ecspresso/ のタスク定義の awslogs-group と合わせる
resource "aws_cloudwatch_log_group" "ecs_api" {
  name              = "/ecs/rc-api-${var.env}"
  retention_in_days = var.ecs_retention_in_days
}

resource "aws_cloudwatch_log_group" "ecs_db_migrator" {
  name              = "/ecs/rc-db-migrator-${var.env}"
  retention_in_days = var.ecs_retention_in_days
}

resource "aws_cloudwatch_log_group" "ecs_compress_video" {
  count             = var.ecs_compress_video_enabled ? 1 : 0
  name              = "/ecs/rc-compress-video-${var.env}"
  retention_in_days = var.ecs_retention_in_days
}

/************************************************************
Lambdaの関数のログ
************************************************************/
# Lambda は、関数の名前から決まる /aws/lambda/<関数の名前> に書く
resource "aws_cloudwatch_log_group" "lambda" {
  for_each          = toset(var.lambda_function_names)
  name              = "/aws/lambda/${each.key}"
  retention_in_days = var.lambda_retention_in_days
}
