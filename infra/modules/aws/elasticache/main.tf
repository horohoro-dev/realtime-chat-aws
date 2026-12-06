/************************************************************
WebSocket の配信（Django Channels の channel layer）に使う Valkey
************************************************************/
# Serverless は複数の AZ に分けて置かれ、通信の TLS とデータの暗号化が常に有効になる。
# 止める機能がないので、夜間と休日も動かしたままにする（docs/adr/0007）。
# channel layer は配信の途中のメッセージしか持たないので、スナップショットは取らない
resource "aws_elasticache_serverless_cache" "channel_layer" {
  name                 = "rc-channel-layer-${var.env}"
  description          = "Django Channels channel layer for WebSocket delivery"
  engine               = "valkey"
  major_engine_version = "9"
  subnet_ids           = var.subnet_ids
  security_group_ids   = var.security_group_ids

  snapshot_retention_limit = 0

  # 使った量に応じて料金がかかるので、上限を付けて、想定外の量で料金が増え続けないようにする
  cache_usage_limits {
    data_storage {
      maximum = var.max_data_storage_gb
      unit    = "GB"
    }
    ecpu_per_second {
      maximum = var.max_ecpu_per_second
    }
  }

  tags = {
    Name = "rc-channel-layer-${var.env}"
  }
}
