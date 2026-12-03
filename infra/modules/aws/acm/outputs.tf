# 検証が終わって発行された証明書の ARN
output "arn" {
  value = aws_acm_certificate_validation.main.certificate_arn
}
