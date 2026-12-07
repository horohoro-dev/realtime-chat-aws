output "bucket_frontend" {
  value = aws_s3_bucket.frontend.bucket
}

output "arn_frontend" {
  value = aws_s3_bucket.frontend.arn
}

output "bucket_regional_domain_name_frontend" {
  value = aws_s3_bucket.frontend.bucket_regional_domain_name
}

output "bucket_attachments" {
  value = try(aws_s3_bucket.attachments[0].bucket, null)
}

output "arn_attachments" {
  value = try(aws_s3_bucket.attachments[0].arn, null)
}
