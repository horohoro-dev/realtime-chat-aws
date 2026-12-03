resource "aws_route53_zone" "realtime_chat" {
  name = var.zone_name
  tags = {
    Name = "rc-zone-${var.env}"
  }
}

resource "aws_route53_record" "realtime_chat" {
  for_each = var.records

  zone_id = aws_route53_zone.realtime_chat.zone_id
  name    = each.value.name
  type    = each.value.type
  # エイリアスレコードには ttl と records を指定できない
  ttl     = each.value.alias == null ? each.value.ttl : null
  records = each.value.alias == null ? each.value.values : null

  dynamic "alias" {
    for_each = each.value.alias != null ? [each.value.alias] : []
    content {
      name                   = alias.value.name
      zone_id                = alias.value.zone_id
      evaluate_target_health = alias.value.evaluate_target_health
    }
  }
}
