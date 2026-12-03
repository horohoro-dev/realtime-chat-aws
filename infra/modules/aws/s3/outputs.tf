output "ci_bucket_name" {
  value = module.ci_log.s3_bucket_id
}

output "ci_bucket_arn" {
  value = module.ci_log.s3_bucket_arn
}

output "terraform_state_bucket_name" {
  value = aws_s3_bucket.terraform_state.id
}

output "terraform_state_bucket_arn" {
  value = aws_s3_bucket.terraform_state.arn
}
