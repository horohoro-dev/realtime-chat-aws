resource "aws_acm_certificate" "main" {
  region                    = var.region
  domain_name               = var.domain_name
  subject_alternative_names = var.subject_alternative_names
  validation_method         = "DNS"

  # ALB や CloudFront に付けたまま作り直せるよう、新しい証明書を先に作る
  lifecycle {
    create_before_destroy = true
  }
}

# 検証用の CNAME は、ドメイン名ごとに1つ。Route 53 のゾーンはグローバルなので、証明書のリージョンに関係なく同じゾーンに作る
resource "aws_route53_record" "validation" {
  for_each = {
    for o in aws_acm_certificate.main.domain_validation_options : o.domain_name => {
      name  = o.resource_record_name
      type  = o.resource_record_type
      value = o.resource_record_value
    }
  }

  zone_id         = var.zone_id
  name            = each.value.name
  type            = each.value.type
  ttl             = 300
  records         = [each.value.value]
  allow_overwrite = true
}

resource "aws_acm_certificate_validation" "main" {
  region                  = var.region
  certificate_arn         = aws_acm_certificate.main.arn
  validation_record_fqdns = [for r in aws_route53_record.validation : r.fqdn]
}
