output "zone_id_realtime_chat" {
  value = aws_route53_zone.realtime_chat.zone_id
}

output "name_servers_realtime_chat" {
  value = aws_route53_zone.realtime_chat.name_servers
}
