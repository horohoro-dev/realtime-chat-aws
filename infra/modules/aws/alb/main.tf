# CloudFront のオリジンにするので、インターネットに向けた ALB にする。
# 受信は SG（security_group モジュールの alb）で、CloudFront のオリジン向けのアドレスだけに絞る
#trivy:ignore:AWS-0053
resource "aws_lb" "main" {
  name                       = "rc-alb-${var.env}"
  load_balancer_type         = "application"
  internal                   = false
  subnets                    = var.public_subnet_ids
  security_groups            = var.security_group_ids
  drop_invalid_header_fields = true

  tags = {
    Name = "rc-alb-${var.env}"
  }
}

resource "aws_lb_target_group" "api" {
  name                 = "rc-api-${var.env}"
  target_type          = "ip"
  protocol             = "HTTP"
  port                 = 8000
  vpc_id               = var.vpc_id
  deregistration_delay = 30

  # /api/health/ は DB に触らずに 200 を返す（backend/config/middleware.py）。
  # 新しいタスクは interval × healthy_threshold（約20秒）で healthy になる
  health_check {
    path                = "/api/health/"
    matcher             = "200"
    interval            = 10
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }

  tags = {
    Name = "rc-api-${var.env}"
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
    target_group_arn = aws_lb_target_group.api.arn
  }
}
