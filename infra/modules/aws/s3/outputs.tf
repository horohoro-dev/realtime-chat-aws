output "bucket_name" {
  value = module.ci_log.s3_bucket_id
}

output "bucket_arn" {
  value = module.ci_log.s3_bucket_arn
}
