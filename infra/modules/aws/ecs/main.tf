# ECS のタスク定義とサービスは、ecspresso（backend/ecspresso/）で作り、デプロイのたびに更新する
resource "aws_ecs_cluster" "main" {
  name = "rc-${var.env}"

  configuration {
    execute_command_configuration {
      logging = "DEFAULT"
    }
  }

  setting {
    name  = "containerInsights"
    value = var.container_insights
  }

  tags = {
    Name = "rc-${var.env}"
  }
}

resource "aws_ecs_cluster_capacity_providers" "main" {
  cluster_name       = aws_ecs_cluster.main.name
  capacity_providers = ["FARGATE", "FARGATE_SPOT"]
}
