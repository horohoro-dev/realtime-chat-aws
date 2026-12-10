resource "aws_sfn_state_machine" "attachments" {
  name     = "rc-attachments-${var.env}"
  type     = "STANDARD"
  role_arn = var.role_arn
  # 定義の中の ${...} は、テンプレートの変数として埋める。JSONata の式は {% ... %} で書く
  definition = templatefile("${path.module}/attachments.asl.json", {
    env        = var.env
    account_id = var.account_id
  })

  encryption_configuration {
    type = "AWS_OWNED_KEY"
  }

  logging_configuration {
    include_execution_data = false
    level                  = "OFF"
  }

  tracing_configuration {
    enabled = false
  }
}
