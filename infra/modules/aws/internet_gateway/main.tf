resource "aws_internet_gateway" "realtime_chat_igw" {
  vpc_id = var.vpc_id
  tags = {
    Name = "rc-igw-${var.env}"
  }
}
