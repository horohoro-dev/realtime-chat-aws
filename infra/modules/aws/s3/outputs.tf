output "bucket_frontend" {
  value = aws_s3_bucket.frontend.bucket
}

output "arn_frontend" {
  value = aws_s3_bucket.frontend.arn
}

output "bucket_regional_domain_name_frontend" {
  value = aws_s3_bucket.frontend.bucket_regional_domain_name
}
