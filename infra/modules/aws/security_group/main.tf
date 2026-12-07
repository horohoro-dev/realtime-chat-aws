/************************************************************
NATインスタンスのSG
************************************************************/
resource "aws_security_group" "nat" {
  name   = "rc-nat-${var.env}"
  vpc_id = var.vpc_id

  tags = {
    Name = "rc-nat-${var.env}"
  }
}

resource "aws_vpc_security_group_ingress_rule" "nat" {
  for_each          = toset(var.private_subnet_cidr_blocks)
  security_group_id = aws_security_group.nat.id
  description       = "Allow traffic from private subnets"
  cidr_ipv4         = each.value
  ip_protocol       = "-1"
}

# NAT インスタンスはプライベートサブネットからインターネットへの通信を中継するので、送信先を限れない
#trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "nat" {
  security_group_id = aws_security_group.nat.id
  description       = "Allow all outbound traffic to the internet"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

/************************************************************
ALBのSG
************************************************************/

resource "aws_security_group" "alb" {
  count       = var.app_enabled ? 1 : 0
  name        = "rc-alb-${var.env}"
  description = "ALB that accepts traffic only from CloudFront"
  vpc_id      = var.vpc_id

  tags = {
    Name = "rc-alb-${var.env}"
  }
}

resource "aws_vpc_security_group_ingress_rule" "alb_https_from_cloudfront" {
  count                        = var.app_enabled ? 1 : 0
  security_group_id            = aws_security_group.alb[0].id
  description                  = "HTTPS from CloudFront VPC origins"
  referenced_security_group_id = var.cloudfront_vpc_origin_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_security_group_ingress_rule" "alb_https_from_notify_result" {
  count                        = var.notify_result_enabled ? 1 : 0
  security_group_id            = aws_security_group.alb[0].id
  description                  = "HTTPS from the Lambda that notifies attachment results"
  referenced_security_group_id = aws_security_group.notify_result[0].id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_security_group_egress_rule" "alb_to_api" {
  count                        = var.app_enabled ? 1 : 0
  security_group_id            = aws_security_group.alb[0].id
  description                  = "HTTP to API ECS tasks"
  referenced_security_group_id = aws_security_group.api[0].id
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

/************************************************************
APIのECSタスクのSG
************************************************************/
resource "aws_security_group" "api" {
  count       = var.app_enabled ? 1 : 0
  name        = "rc-api-${var.env}"
  description = "API ECS tasks"
  vpc_id      = var.vpc_id

  tags = {
    Name = "rc-api-${var.env}"
  }
}

resource "aws_vpc_security_group_ingress_rule" "api_from_alb" {
  count                        = var.app_enabled ? 1 : 0
  security_group_id            = aws_security_group.api[0].id
  description                  = "HTTP from ALB"
  referenced_security_group_id = aws_security_group.alb[0].id
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

# ECR、Secrets Manager、CloudWatch Logs などの AWS の API に、NAT インスタンスを通して HTTPS でつなぐ。
# VPC エンドポイントを置いていないので、送信先のアドレスを限れない
#trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "api_https" {
  count             = var.app_enabled ? 1 : 0
  security_group_id = aws_security_group.api[0].id
  description       = "HTTPS to AWS APIs through the NAT instance"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "api_to_rds" {
  count                        = var.app_enabled ? 1 : 0
  security_group_id            = aws_security_group.api[0].id
  description                  = "PostgreSQL to RDS"
  referenced_security_group_id = aws_security_group.rds[0].id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

# ElastiCache Serverless の接続先のポート。6380 の読み取り用の接続先は使わない
resource "aws_vpc_security_group_egress_rule" "api_to_elasticache" {
  count                        = var.elasticache_enabled ? 1 : 0
  security_group_id            = aws_security_group.api[0].id
  description                  = "Valkey to ElastiCache"
  referenced_security_group_id = aws_security_group.elasticache[0].id
  ip_protocol                  = "tcp"
  from_port                    = 6379
  to_port                      = 6379
}

/************************************************************
DBのマイグレーションのECSタスクのSG。受信は受けない
************************************************************/
resource "aws_security_group" "db_migrator" {
  count       = var.app_enabled ? 1 : 0
  name        = "rc-db-migrator-${var.env}"
  description = "DB migration ECS tasks"
  vpc_id      = var.vpc_id

  tags = {
    Name = "rc-db-migrator-${var.env}"
  }
}

# ECR、Secrets Manager、CloudWatch Logs などの AWS の API に、NAT インスタンスを通して HTTPS でつなぐ。
# VPC エンドポイントを置いていないので、送信先のアドレスを限れない
#trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "db_migrator_https" {
  count             = var.app_enabled ? 1 : 0
  security_group_id = aws_security_group.db_migrator[0].id
  description       = "HTTPS to AWS APIs through the NAT instance"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "db_migrator_to_rds" {
  count                        = var.app_enabled ? 1 : 0
  security_group_id            = aws_security_group.db_migrator[0].id
  description                  = "PostgreSQL to RDS"
  referenced_security_group_id = aws_security_group.rds[0].id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

/************************************************************
RDSのSG
************************************************************/
# RDS から外へは接続しないので、送信の許可はない
resource "aws_security_group" "rds" {
  count       = var.app_enabled ? 1 : 0
  name        = "rc-rds-${var.env}"
  description = "RDS PostgreSQL"
  vpc_id      = var.vpc_id

  tags = {
    Name = "rc-rds-${var.env}"
  }
}

resource "aws_vpc_security_group_ingress_rule" "rds_from_api" {
  count                        = var.app_enabled ? 1 : 0
  security_group_id            = aws_security_group.rds[0].id
  description                  = "PostgreSQL from API ECS tasks"
  referenced_security_group_id = aws_security_group.api[0].id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_vpc_security_group_ingress_rule" "rds_from_db_migrator" {
  count                        = var.app_enabled ? 1 : 0
  security_group_id            = aws_security_group.rds[0].id
  description                  = "PostgreSQL from DB migration ECS tasks"
  referenced_security_group_id = aws_security_group.db_migrator[0].id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

/************************************************************
ElastiCacheのSG
************************************************************/
# ElastiCache から外へは接続しないので、送信の許可はない
resource "aws_security_group" "elasticache" {
  count       = var.elasticache_enabled ? 1 : 0
  name        = "rc-elasticache-${var.env}"
  description = "ElastiCache Serverless for the channel layer"
  vpc_id      = var.vpc_id

  tags = {
    Name = "rc-elasticache-${var.env}"
  }
}

resource "aws_vpc_security_group_ingress_rule" "elasticache_from_api" {
  count                        = var.elasticache_enabled ? 1 : 0
  security_group_id            = aws_security_group.elasticache[0].id
  description                  = "Valkey from API ECS tasks"
  referenced_security_group_id = aws_security_group.api[0].id
  ip_protocol                  = "tcp"
  from_port                    = 6379
  to_port                      = 6379
}

/************************************************************
添付の処理の結果を API に知らせる Lambda の SG。受信は受けない
************************************************************/
resource "aws_security_group" "notify_result" {
  count       = var.notify_result_enabled ? 1 : 0
  name        = "rc-notify-result-${var.env}"
  description = "Lambda that notifies attachment results to the API"
  vpc_id      = var.vpc_id

  tags = {
    Name = "rc-notify-result-${var.env}"
  }
}

# 内部向けの ALB に HTTPS で結果を送り、Secrets Manager には NAT インスタンスを通して HTTPS でつなぐ。
# VPC エンドポイントを置いていないので、送信先のアドレスを限れない
#trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "notify_result_https" {
  count             = var.notify_result_enabled ? 1 : 0
  security_group_id = aws_security_group.notify_result[0].id
  description       = "HTTPS to the internal ALB and AWS APIs through the NAT instance"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

/************************************************************
添付の動画を圧縮する ECS のタスクの SG。受信は受けない
************************************************************/
resource "aws_security_group" "compress_video" {
  count       = var.compress_video_enabled ? 1 : 0
  name        = "rc-compress-video-${var.env}"
  description = "ECS tasks that compress attached videos"
  vpc_id      = var.vpc_id

  tags = {
    Name = "rc-compress-video-${var.env}"
  }
}

# ECR からのイメージの取得と CloudWatch Logs への書き込みは NAT インスタンスを、
# S3 の読み書きはゲートウェイエンドポイントを通る。どちらも HTTPS で、
# NAT インスタンスの先の AWS の API のアドレスは決まらないので、送信先のアドレスを限れない
#trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "compress_video_https" {
  count             = var.compress_video_enabled ? 1 : 0
  security_group_id = aws_security_group.compress_video[0].id
  description       = "HTTPS to AWS APIs through the NAT instance and the S3 gateway endpoint"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}
