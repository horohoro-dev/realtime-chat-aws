output "bucket_name" {
  value = aws_s3_bucket.ci_log.id
}

output "bucket_arn" {
  value = aws_s3_bucket.ci_log.arn
}
