# HCP Terraform の OIDC トークンの sub は、
# organization:<組織>:project:<プロジェクト>:workspace:<ワークスペース>:run_phase:<plan|apply> の形になる。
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

/************************************************************
RDSの拡張モニタリングで、OSの指標をCloudWatch Logsに送るためのIAMロール
************************************************************/
resource "aws_iam_role" "rds_monitoring" {
  name        = "rc-rds-monitoring-${var.env}"
  description = "Allows RDS to send Enhanced Monitoring metrics to CloudWatch Logs."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "monitoring.rds.amazonaws.com"
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "rds_monitoring" {
  for_each = {
    rds_enhanced_monitoring_role = "arn:aws:iam::aws:policy/service-role/AmazonRDSEnhancedMonitoringRole"
  }

  role       = aws_iam_role.rds_monitoring.name
  policy_arn = each.value
}
