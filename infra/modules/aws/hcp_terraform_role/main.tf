# HCP Terraform の動的な認証情報（dynamic provider credentials）で使う OIDC プロバイダーとロール。
# トークンの sub は organization:<組織>:project:<プロジェクト>:workspace:<ワークスペース>:run_phase:<plan|apply> の形になる。
# PR の speculative plan も run_phase は plan になる。HCP Terraform はフォークからの PR では plan を動かさない
locals {
  hcp_sub_prefix = "organization:${var.hcp_organization}:project:${var.hcp_project}:workspace:${var.hcp_workspace}"
}

/************************************************************
HCP Terraform OIDC Provider
************************************************************/
resource "aws_iam_openid_connect_provider" "hcp_terraform" {
  url            = "https://app.terraform.io"
  client_id_list = ["aws.workload.identity"]
}

/************************************************************
hcp-terraform-plan
************************************************************/
resource "aws_iam_role" "plan" {
  name        = "hcp-terraform-plan-${var.env}"
  description = "IAM role for terraform plan from HCP Terraform"
  tags = {
    Name = "hcp-terraform-plan-${var.env}"
  }
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRoleWithWebIdentity"
        Effect = "Allow"
        Principal = {
          Federated = aws_iam_openid_connect_provider.hcp_terraform.arn
        }
        Condition = {
          StringEquals = {
            "app.terraform.io:aud" = "aws.workload.identity"
            "app.terraform.io:sub" = "${local.hcp_sub_prefix}:run_phase:plan"
          }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "plan" {
  role       = aws_iam_role.plan.name
  policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess"
}

/************************************************************
hcp-terraform-apply
************************************************************/
# apply の run は、ワークスペースで人が Confirm & Apply を押したあとにだけ動く
resource "aws_iam_role" "apply" {
  name        = "hcp-terraform-apply-${var.env}"
  description = "IAM role for terraform apply from HCP Terraform"
  tags = {
    Name = "hcp-terraform-apply-${var.env}"
  }
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRoleWithWebIdentity"
        Effect = "Allow"
        Principal = {
          Federated = aws_iam_openid_connect_provider.hcp_terraform.arn
        }
        Condition = {
          StringEquals = {
            "app.terraform.io:aud" = "aws.workload.identity"
            "app.terraform.io:sub" = "${local.hcp_sub_prefix}:run_phase:apply"
          }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "apply" {
  role       = aws_iam_role.apply.name
  policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess"
}
