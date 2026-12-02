/************************************************************
GitHub Actions OIDC Provider
************************************************************/
resource "aws_iam_openid_connect_provider" "github_actions" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

/************************************************************
terraform-plan
************************************************************/
# GitHub の OIDC トークンの sub は、PR のジョブでは repo:<owner>/<repo>:pull_request、
# Environment を指定しない push のジョブでは repo:<owner>/<repo>:ref:refs/heads/<branch> になる
resource "aws_iam_role" "terraform_plan" {
  name        = "terraform-plan-${var.env}"
  description = "IAM role for terraform plan from GitHub Actions"
  tags = {
    Name = "terraform-plan-${var.env}"
  }
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRoleWithWebIdentity"
        Effect = "Allow"
        Principal = {
          Federated = aws_iam_openid_connect_provider.github_actions.arn
        }
        Condition = {
          StringEquals = {
            "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
            "token.actions.githubusercontent.com:sub" = [
              "repo:${var.github_repository}:pull_request",
              "repo:${var.github_repository}:ref:refs/heads/${var.github_branch}",
            ]
          }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "terraform_plan" {
  for_each = {
    read_only_access   = "arn:aws:iam::aws:policy/ReadOnlyAccess"
    tfstate_read_write = aws_iam_policy.tfstate_read_write.arn
    ci_log_write       = aws_iam_policy.ci_log_write.arn
  }

  role       = aws_iam_role.terraform_plan.name
  policy_arn = each.value
}

/************************************************************
terraform-apply
************************************************************/
# Environment を指定したジョブでは、sub が repo:<owner>/<repo>:environment:<env> になる。
# Environment の承認を通ったジョブだけが、このロールを引き受けられる
resource "aws_iam_role" "terraform_apply" {
  name        = "terraform-apply-${var.env}"
  description = "IAM role for terraform apply from GitHub Actions"
  tags = {
    Name = "terraform-apply-${var.env}"
  }
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRoleWithWebIdentity"
        Effect = "Allow"
        Principal = {
          Federated = aws_iam_openid_connect_provider.github_actions.arn
        }
        Condition = {
          StringEquals = {
            "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
            "token.actions.githubusercontent.com:sub" = "repo:${var.github_repository}:environment:${var.env}"
          }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "terraform_apply" {
  for_each = {
    administrator_access = "arn:aws:iam::aws:policy/AdministratorAccess"
  }

  role       = aws_iam_role.terraform_apply.name
  policy_arn = each.value
}
