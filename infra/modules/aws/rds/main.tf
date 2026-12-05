# 受信の許可は、DB に接続するもの（ECS のタスクなど）の SG を指定して足す。RDS から外へは接続しないので、送信の許可はない
resource "aws_security_group" "main" {
  name        = "rc-rds-${var.env}"
  description = "RDS PostgreSQL"
  vpc_id      = var.vpc_id

  tags = {
    Name = "rc-rds-${var.env}"
  }
}

resource "aws_db_subnet_group" "main" {
  name       = "rc-db-${var.env}"
  subnet_ids = var.subnet_ids

  tags = {
    Name = "rc-db-${var.env}"
  }
}

resource "aws_db_parameter_group" "main" {
  name   = "rc-db-${var.env}"
  family = "postgres17"

  # TLS を使わない接続を DB が拒否する
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }

  tags = {
    Name = "rc-db-${var.env}"
  }
}

resource "aws_db_instance" "main" {
  identifier     = "rc-db-${var.env}"
  engine         = "postgres"
  engine_version = "17"
  # 標準サポートが終わったメジャーバージョンを延長サポート（有料）に移さない。期限までにアップグレードする
  engine_lifecycle_support = "open-source-rds-extended-support-disabled"
  instance_class           = var.instance_class

  db_name  = var.db_name
  username = var.master_username
  # パスワードは RDS が作り、Secrets Manager のシークレットに置いてローテーションする
  manage_master_user_password         = true
  iam_database_authentication_enabled = true

  allocated_storage     = var.allocated_storage
  max_allocated_storage = var.max_allocated_storage
  storage_type          = "gp3"
  storage_encrypted     = true

  db_subnet_group_name   = aws_db_subnet_group.main.name
  parameter_group_name   = aws_db_parameter_group.main.name
  vpc_security_group_ids = [aws_security_group.main.id]
  publicly_accessible    = false
  multi_az               = var.multi_az

  backup_retention_period = var.backup_retention_period
  backup_window           = var.backup_window
  maintenance_window      = var.maintenance_window
  copy_tags_to_snapshot   = true

  performance_insights_enabled          = var.performance_insights_retention_period > 0
  performance_insights_retention_period = var.performance_insights_retention_period > 0 ? var.performance_insights_retention_period : null
  monitoring_interval                   = var.monitoring_interval
  monitoring_role_arn                   = var.monitoring_interval > 0 ? var.monitoring_role_arn : null

  auto_minor_version_upgrade = true
  deletion_protection        = var.deletion_protection
  skip_final_snapshot        = false
  final_snapshot_identifier  = "rc-db-${var.env}-final"

  tags = {
    Name = "rc-db-${var.env}"
  }
}
