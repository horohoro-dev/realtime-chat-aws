# 暗号化のキーを指定しないので、ボールトは AWS 管理のキー（aws/backup）を使う。
# RDS の復旧ポイントは、元のインスタンスのキー（aws/rds）で暗号化されたまま保存される
resource "aws_backup_vault" "main" {
  name = "rc-${var.env}"

  tags = {
    Name = "rc-${var.env}"
  }
}

# changeable_for_days を指定しないので、ガバナンスモードになる。
# backup:DeleteBackupVaultLockConfiguration の権限があれば、ロックを外せる
resource "aws_backup_vault_lock_configuration" "main" {
  count              = var.vault_lock != null ? 1 : 0
  backup_vault_name  = aws_backup_vault.main.name
  min_retention_days = var.vault_lock.min_retention_days
  max_retention_days = var.vault_lock.max_retention_days
}

resource "aws_backup_plan" "main" {
  name = "rc-${var.env}"

  rule {
    rule_name                    = "daily"
    target_vault_name            = aws_backup_vault.main.name
    schedule                     = var.schedule.expression
    schedule_expression_timezone = var.schedule.timezone
    start_window                 = var.schedule.start_window
    completion_window            = var.schedule.completion_window

    lifecycle {
      delete_after = var.delete_after_days
    }
  }

  tags = {
    Name = "rc-${var.env}"
  }
}

resource "aws_backup_selection" "rds" {
  name         = "rds"
  plan_id      = aws_backup_plan.main.id
  iam_role_arn = var.role_arn
  resources    = var.rds_instance_arns
}
