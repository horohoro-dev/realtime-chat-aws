resource "aws_acm_certificate" "main" {
  region            = var.region
  domain_name       = var.domain_name
  validation_method = "DNS"
}
