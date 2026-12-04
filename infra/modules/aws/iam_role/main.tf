# このリポジトリの OIDC トークンの sub は、repo:<owner>@<owner_id>/<repo>@<repo_id>:<文脈> の形になる。
# ID を含むので、同じ名前で作り直された別のリポジトリのトークンは一致しない
locals {
  github_owner      = split("/", var.github_repository)[0]
  github_repo       = split("/", var.github_repository)[1]
  github_sub_prefix = "repo:${local.github_owner}@${var.github_owner_id}/${local.github_repo}@${var.github_repository_id}"
}

# HCP Terraform の OIDC トークンの sub は、
# organization:<組織>:project:<プロジェクト>:workspace:<ワークスペース>:run_phase:<plan|apply> の形になる。
# PR の speculative plan も run_phase は plan になる。HCP Terraform はフォークからの PR では plan を動かさない
locals {
  hcp_sub_prefix = "organization:${var.hcp_organization}:project:${var.hcp_project}:workspace:${var.hcp_workspace}"
}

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
# sub の <文脈> は、PR のジョブでは pull_request、
# Environment を指定しない push のジョブでは ref:refs/heads/<branch> になる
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
              "${local.github_sub_prefix}:pull_request",
              "${local.github_sub_prefix}:ref:refs/heads/${var.github_branch}",
            ]
          }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "terraform_plan" {
  for_each = {
    read_only_access  = "arn:aws:iam::aws:policy/ReadOnlyAccess"
    tfstate_read_lock = aws_iam_policy.tfstate_read_lock.arn
    ci_log_write      = aws_iam_policy.ci_log_write.arn
  }

  role       = aws_iam_role.terraform_plan.name
  policy_arn = each.value
}

/************************************************************
terraform-apply
************************************************************/
# Environment を指定したジョブでは、sub の <文脈> が environment:<env> になる。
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
            "token.actions.githubusercontent.com:sub" = "${local.github_sub_prefix}:environment:${var.env}"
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
resource "aws_iam_role" "hcp_terraform_plan" {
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

resource "aws_iam_role_policy_attachment" "hcp_terraform_plan" {
  for_each = {
    read_only_access = "arn:aws:iam::aws:policy/ReadOnlyAccess"
  }

  role       = aws_iam_role.hcp_terraform_plan.name
  policy_arn = each.value
}

/************************************************************
hcp-terraform-apply
************************************************************/
# apply の run は、ワークスペースで人が Confirm & Apply を押したあとにだけ動く
resource "aws_iam_role" "hcp_terraform_apply" {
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

resource "aws_iam_role_policy_attachment" "hcp_terraform_apply" {
  for_each = {
    administrator_access = "arn:aws:iam::aws:policy/AdministratorAccess"
  }

  role       = aws_iam_role.hcp_terraform_apply.name
  policy_arn = each.value
}

/************************************************************
EC2 NATインスタンスへSession ManagerでアクセスするためのIAMロール
************************************************************/
resource "aws_iam_role" "rc_nat" {
  name        = "rc-nat-${var.env}"
  description = "Allows the NAT instance to connect to AWS Systems Manager Session Manager without using SSH."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "ec2.amazonaws.com"
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "rc_nat" {
  for_each = {
    ssm_managed_instance_core = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
  }

  role       = aws_iam_role.rc_nat.name
  policy_arn = each.value
}

resource "aws_iam_instance_profile" "rc_nat" {
  name = "rc-nat-${var.env}"
  role = aws_iam_role.rc_nat.name
}
