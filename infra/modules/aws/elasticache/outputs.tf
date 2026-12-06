output "arn" {
  value = aws_elasticache_serverless_cache.channel_layer.arn
}

output "address" {
  value = aws_elasticache_serverless_cache.channel_layer.endpoint[0].address
}

output "port" {
  value = aws_elasticache_serverless_cache.channel_layer.endpoint[0].port
}

# Serverless は TLS の接続だけを受けるので、rediss:// にする。DB の番号は付けない
output "url" {
  value = "rediss://${aws_elasticache_serverless_cache.channel_layer.endpoint[0].address}:${aws_elasticache_serverless_cache.channel_layer.endpoint[0].port}"
}
