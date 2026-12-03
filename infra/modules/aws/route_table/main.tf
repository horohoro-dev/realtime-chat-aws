resource "aws_route_table" "public" {
  vpc_id = var.vpc_id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = var.internet_gateway_id
  }
  tags = {
    Name = "rc-rtb-public-${var.env}"
  }
}

resource "aws_route_table_association" "public" {
  for_each       = var.public_subnet_ids
  route_table_id = aws_route_table.public.id
  subnet_id      = each.value
}

resource "aws_route_table" "private" {
  for_each = var.private_subnet_ids
  vpc_id   = var.vpc_id

  # NAT インスタンスのネットワークインターフェースが渡されていない AZ には、外への経路を作らない
  dynamic "route" {
    for_each = contains(keys(var.nat_network_interface_ids), each.key) ? [var.nat_network_interface_ids[each.key]] : []

    content {
      cidr_block           = "0.0.0.0/0"
      network_interface_id = route.value
    }
  }
  tags = {
    Name = "rc-rtb-private-${each.key}-${var.env}"
  }
}

# 明示的に関連付けていないサブネットは、メインのルートテーブル（1a のプライベート）を使う。
# VPC が自動で作ったルートテーブルは、メインでなくなるので削除できる
resource "aws_main_route_table_association" "private" {
  vpc_id         = var.vpc_id
  route_table_id = aws_route_table.private["1a"].id
}

resource "aws_route_table_association" "private" {
  for_each       = var.private_subnet_ids
  route_table_id = aws_route_table.private[each.key].id
  subnet_id      = each.value
}
