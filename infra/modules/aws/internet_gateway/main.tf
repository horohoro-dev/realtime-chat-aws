resource "aws_internet_gateway" "realtime_chat" {
  vpc_id = var.vpc_id
  tags = {
    Name = "rc-igw-${var.env}"
  }
}
