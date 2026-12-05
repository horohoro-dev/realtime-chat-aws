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

  allocated_storage     = 20
  max_allocated_storage = 100
  storage_type          = "gp3"
  storage_encrypted     = true

  db_subnet_group_name   = aws_db_subnet_group.main.name
  parameter_group_name   = aws_db_parameter_group.main.name
  vpc_security_group_ids = [aws_security_group.main.id]
  publicly_accessible    = false
  multi_az               = var.multi_az

  # UTC。日本時間の 3:00〜3:30 にバックアップ、月曜 4:00〜4:30 にメンテナンス
  backup_retention_period = 7
  backup_window           = "18:00-18:30"
  maintenance_window      = "sun:19:00-sun:19:30"
  copy_tags_to_snapshot   = true

  # Performance Insights は保持が7日なら無料
  performance_insights_enabled          = true
  performance_insights_retention_period = 7
  monitoring_interval                   = 60
  monitoring_role_arn                   = var.monitoring_role_arn

  auto_minor_version_upgrade = true
  deletion_protection        = true
  skip_final_snapshot        = false
  final_snapshot_identifier  = "rc-db-${var.env}-final"

  tags = {
    Name = "rc-db-${var.env}"
  }
}
