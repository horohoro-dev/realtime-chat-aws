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
  for_each       = toset(var.public_subnet_ids)
  route_table_id = aws_route_table.public.id
  subnet_id      = each.value
}

resource "aws_route_table" "private" {
  vpc_id = var.vpc_id

  # NAT用ネットワークインターフェースが未作成の環境では
  # 送信先0.0.0.0/0、ターゲットにNATインスタンスを指定したルートを作成しない
  dynamic "route" {
    for_each = var.nat_network_interface_id == null ? [] : [var.nat_network_interface_id]

    content {
      cidr_block           = "0.0.0.0/0"
      network_interface_id = route.value
    }
  }
  tags = {
    Name = "rc-rtb-private-${var.env}"
  }
}

# VPC作成時に自動生成されたルートテーブルをメインから外して削除可能にする
resource "aws_main_route_table_association" "private" {
  vpc_id         = var.vpc_id
  route_table_id = aws_route_table.private.id
}

resource "aws_route_table_association" "private" {
  for_each       = toset(var.private_subnet_ids)
  route_table_id = aws_route_table.private.id
  subnet_id      = each.value
}
