resource "aws_instance" "nat_1a" {
  ami                    = var.nat_1a.ami_id
  instance_type          = "t2.micro"
  subnet_id              = var.public_subnet_id
  vpc_security_group_ids = [var.nat_1a.security_group_id]
  iam_instance_profile   = var.nat_1a.iam_instance_profile
  source_dest_check      = false
  root_block_device {
    delete_on_termination = true
    volume_size           = 8
    volume_type           = "gp3"
    encrypted             = true
  }
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }
  tags = {
    Name = "rc-nat-1a-${var.env}"
  }
}

resource "aws_instance" "nat_1c" {
  count = var.nat_1c == null ? 0 : 1

  ami                    = var.nat_1c.ami_id
  instance_type          = "t2.micro"
  subnet_id              = var.nat_1c.subnet_id
  vpc_security_group_ids = [var.nat_1c.security_group_id]
  iam_instance_profile   = var.nat_1c.iam_instance_profile
  source_dest_check      = false
  root_block_device {
    delete_on_termination = true
    volume_size           = 8
    volume_type           = "gp3"
    encrypted             = true
  }
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }
  tags = {
    Name = "rc-nat-1c-${var.env}"
  }
}
