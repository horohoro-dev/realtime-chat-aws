# infra/<環境>/backend.tf の bucket と同じ名前になる
output "bucket" {
  value = aws_s3_bucket.tfstate.bucket
}
