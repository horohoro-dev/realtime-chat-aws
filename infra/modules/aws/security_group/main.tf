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
