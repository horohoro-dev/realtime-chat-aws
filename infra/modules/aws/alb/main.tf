data "aws_ec2_managed_prefix_list" "cloudfront_origin_facing" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}

resource "aws_security_group" "main" {
  name        = "rc-alb-${var.env}"
  description = "ALB that accepts traffic only from CloudFront"
  vpc_id      = var.vpc_id

  tags = {
    Name = "rc-alb-${var.env}"
  }
}

resource "aws_vpc_security_group_ingress_rule" "https_from_cloudfront" {
  security_group_id = aws_security_group.main.id
  description       = "HTTPS from CloudFront origin-facing servers"
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront_origin_facing.id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

# CloudFront のオリジンにするので、インターネットに向けた ALB にする。
# 受信は SG で CloudFront のオリジン向けのアドレスだけに絞る
#trivy:ignore:AWS-0053
resource "aws_lb" "main" {
  name                       = "rc-alb-${var.env}"
  load_balancer_type         = "application"
  internal                   = false
  subnets                    = var.public_subnet_ids
  security_groups            = [aws_security_group.main.id]
  drop_invalid_header_fields = true

  tags = {
    Name = "rc-alb-${var.env}"
  }
}

resource "aws_lb_target_group" "backend" {
  name                 = "rc-backend-${var.env}"
  target_type          = "ip"
  protocol             = "HTTP"
  port                 = 8000
  vpc_id               = var.vpc_id
  deregistration_delay = 30

  # /api/health/ は DB に触らずに 200 を返す（backend/config/middleware.py）
  health_check {
    path                = "/api/health/"
    matcher             = "200"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }

  tags = {
    Name = "rc-backend-${var.env}"
  }
}

resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.main.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.certificate_arn

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.backend.arn
  }
}
