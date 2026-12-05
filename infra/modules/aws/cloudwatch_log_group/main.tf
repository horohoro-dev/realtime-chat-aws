/************************************************************
ECSのタスクのログ
************************************************************/
# ロググループの名前は、backend/ecspresso/ のタスク定義の awslogs-group と合わせる
resource "aws_cloudwatch_log_group" "ecs_backend" {
  name              = "/ecs/rc-backend-${var.env}"
  retention_in_days = var.ecs_retention_in_days
}

resource "aws_cloudwatch_log_group" "ecs_db_migrator" {
  name              = "/ecs/rc-db-migrator-${var.env}"
  retention_in_days = var.ecs_retention_in_days
}
