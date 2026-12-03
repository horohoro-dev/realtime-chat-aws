/************************************************************
tfstate Read and Lock
************************************************************/
# plan は state を書かないので、state 本体は読むだけにする。
# ロックファイル（use_lockfile）は、plan のあいだ作って消すので、書き込みと削除を許す
resource "aws_iam_policy" "tfstate_read_lock" {
  name = "tfstate-read-lock-${var.env}"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "s3:ListBucket",
        ]
        Resource = "arn:aws:s3:::${var.tfstate_bucket}"
      },
      {
        Effect = "Allow"
        Action = [
          "s3:GetObject",
        ]
        Resource = "arn:aws:s3:::${var.tfstate_bucket}/${var.tfstate_key}"
      },
      {
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:PutObject",
          "s3:DeleteObject",
        ]
        Resource = "arn:aws:s3:::${var.tfstate_bucket}/${var.tfstate_key}.tflock"
      }
    ]
  })
}

/************************************************************
CI Log Write
************************************************************/
resource "aws_iam_policy" "ci_log_write" {
  name = "terraform-ci-log-write-${var.env}"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "s3:PutObject",
        ]
        Resource = [
          "${var.ci_bucket_arn}/plans/*",
          "${var.ci_bucket_arn}/logs/*",
        ]
      }
    ]
  })
}
