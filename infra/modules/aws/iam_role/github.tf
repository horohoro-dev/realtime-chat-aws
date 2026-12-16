locals {
  github_deploy_arn_prefix = "arn:aws:%s:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}"

  # GitHub の OIDC のトークンの sub は repo:<オーナー>@<オーナーの ID>/<リポジトリ>@<リポジトリの ID>:<文脈> の形。
  # 文脈は、ジョブに environment を付けると environment:<名前>、付けないと ref:refs/heads/<ブランチ> になる
  github_deploy_sub = local.github_deploy_enabled ? format(
    "repo:%s@%d/%s@%d:%s",
    split("/", var.github_deploy.repository)[0], var.github_deploy.owner_id,
    split("/", var.github_deploy.repository)[1], var.github_deploy.repository_id,
    var.github_deploy.environment != null ? "environment:${var.github_deploy.environment}" : "ref:refs/heads/${var.github_deploy.branch}",
  ) : null
  github_image_source_sub = local.github_image_source_enabled ? format(
    "repo:%s@%d/%s@%d:environment:%s",
    split("/", var.github_image_source.repository)[0], var.github_image_source.owner_id,
    split("/", var.github_image_source.repository)[1], var.github_image_source.repository_id,
    var.github_image_source.environment,
  ) : null
}

/************************************************************
GitHub Actions のデプロイ用のロール
************************************************************/
# アプリのデプロイ（イメージの push、ecspresso での ECS の更新、lambroll での Lambda の関数の作成と更新、画面のファイルの S3 への配置と CloudFront のキャッシュの削除）にだけ使う。
# このロールには Terraform の apply の権限を付けない。
# タスク定義に渡す ECS のロール（main.tf の ECS のタスクの実行ロールと API のタスクロール）が要るので、github_deploy を渡すときは ecs も渡す。
# lambroll が関数に渡す実行ロール（main.tf の添付の処理とプロフィール画像の Lambda のロール）も PassRole する

resource "aws_iam_openid_connect_provider" "github_actions" {
  count          = local.github_oidc_enabled ? 1 : 0
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

resource "aws_iam_role" "github_deploy" {
  count       = local.github_deploy_enabled ? 1 : 0
  name        = "github-deploy-${var.env}"
  description = "Deploys the application from GitHub Actions"
  tags = {
    Name = "github-deploy-${var.env}"
  }
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRoleWithWebIdentity"
        Effect    = "Allow"
        Principal = { Federated = aws_iam_openid_connect_provider.github_actions[0].arn }
        Condition = {
          StringEquals = {
            "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
            "token.actions.githubusercontent.com:sub" = local.github_deploy_sub
          }
        }
      }
    ]
  })
}

# 次の操作は、AWS の仕様でリソースを指定できないので、Resource を * にする。
# - ecr:GetAuthorizationToken
# - ecs:RegisterTaskDefinition、ecs:DescribeTaskDefinition
# - application-autoscaling:DescribeScalableTargets（ecspresso がサービスの状態を見るときに呼ぶ）
# - ec2:DescribeSecurityGroups、ec2:DescribeSubnets、ec2:DescribeVpcs
#trivy:ignore:AWS-0057
resource "aws_iam_role_policy" "github_deploy" {
  count = local.github_deploy_enabled ? 1 : 0
  name  = "deploy"
  role  = aws_iam_role.github_deploy[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([
      {
        Sid      = "EcrLogin"
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        Sid    = "EcrPush"
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability",
          "ecr:BatchGetImage",
          "ecr:CompleteLayerUpload",
          "ecr:DescribeImages",
          "ecr:InitiateLayerUpload",
          "ecr:PutImage",
          "ecr:UploadLayerPart",
        ]
        Resource = var.github_deploy.ecr_repository_arn
      },
      # DB が止まっている時間帯には、サービスを更新せずにデプロイを失敗で終える
      {
        Sid      = "RdsStatus"
        Effect   = "Allow"
        Action   = "rds:DescribeDBInstances"
        Resource = var.github_deploy.rds_instance_arn
      },
      {
        Sid      = "ImageTagParameter"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:PutParameter"]
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.image_tag_parameter_name}"
      },
      # deploy-prd は、stg のこの値のタグのイメージを prd に写す
      {
        Sid      = "VerifiedImageTagParameter"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter", "ssm:PutParameter"]
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.verified_image_tag_parameter_name}"
      },
      # 次のデプロイは、サービスのタスク定義がこの値と違えば、DB への接続の確認を含めてすべての手順を動かす。
      # サービスの更新か DB への接続の確認に失敗したときは、サービスをこの値のタスク定義に戻す
      {
        Sid      = "VerifiedTaskDefinitionParameter"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter", "ssm:PutParameter"]
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.verified_task_definition_parameter_name}"
      },
      {
        Sid      = "EcspressoParameters"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter", "ssm:GetParameters"]
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.ecspresso_parameter_prefix}/*"
      },
      {
        Sid      = "TaskDefinitions"
        Effect   = "Allow"
        Action   = ["ecs:RegisterTaskDefinition", "ecs:DescribeTaskDefinition"]
        Resource = "*"
      },
      {
        Sid      = "TagOnCreate"
        Effect   = "Allow"
        Action   = "ecs:TagResource"
        Resource = "*"
        Condition = {
          StringEquals = {
            "ecs:CreateAction" = ["RegisterTaskDefinition", "CreateService", "RunTask"]
          }
        }
      },
      {
        Sid      = "Cluster"
        Effect   = "Allow"
        Action   = "ecs:DescribeClusters"
        Resource = var.github_deploy.ecs_cluster_arn
      },
      {
        Sid    = "Services"
        Effect = "Allow"
        Action = ["ecs:CreateService", "ecs:DescribeServices", "ecs:UpdateService", "ecs:ListServiceDeployments"]
        Resource = [
          for name in var.github_deploy.ecs_service_names :
          "${format(local.github_deploy_arn_prefix, "ecs")}:service/${var.github_deploy.ecs_cluster_name}/${name}"
        ]
      },
      # ecspresso deploy は、サービスの更新が終わるまで、サービスのデプロイ（service-deployment）の状態を読んで待つ。
      # ecs:DescribeServiceDeployments は、service と service-deployment の両方のリソースへの許可が要る
      {
        Sid    = "ServiceDeployments"
        Effect = "Allow"
        Action = "ecs:DescribeServiceDeployments"
        Resource = flatten([
          for name in var.github_deploy.ecs_service_names : [
            "${format(local.github_deploy_arn_prefix, "ecs")}:service/${var.github_deploy.ecs_cluster_name}/${name}",
            "${format(local.github_deploy_arn_prefix, "ecs")}:service-deployment/${var.github_deploy.ecs_cluster_name}/${name}/*",
          ]
        ])
      },
      {
        Sid    = "RunTask"
        Effect = "Allow"
        Action = "ecs:RunTask"
        Resource = [
          for family in var.github_deploy.ecs_run_task_families :
          "${format(local.github_deploy_arn_prefix, "ecs")}:task-definition/${family}:*"
        ]
        Condition = {
          ArnEquals = { "ecs:cluster" = var.github_deploy.ecs_cluster_arn }
        }
      },
      {
        Sid      = "Tasks"
        Effect   = "Allow"
        Action   = ["ecs:DescribeTasks", "ecs:StopTask"]
        Resource = "${format(local.github_deploy_arn_prefix, "ecs")}:task/${var.github_deploy.ecs_cluster_name}/*"
      },
      {
        Sid      = "ListTasks"
        Effect   = "Allow"
        Action   = "ecs:ListTasks"
        Resource = "*"
        Condition = {
          ArnEquals = { "ecs:cluster" = var.github_deploy.ecs_cluster_arn }
        }
      },
      {
        Sid      = "AutoScalingRead"
        Effect   = "Allow"
        Action   = "application-autoscaling:DescribeScalableTargets"
        Resource = "*"
      },
      {
        Sid    = "PassTaskRoles"
        Effect = "Allow"
        Action = "iam:PassRole"
        Resource = [
          aws_iam_role.ecs_task_execution[0].arn,
          aws_iam_role.ecs_task_execution_db_migrator[0].arn,
          aws_iam_role.ecs_task_api[0].arn,
        ]
        Condition = {
          StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" }
        }
      },
      {
        Sid      = "ReadTaskLogs"
        Effect   = "Allow"
        Action   = ["logs:GetLogEvents", "logs:FilterLogEvents"]
        Resource = [for arn in var.github_deploy.log_group_arns : "${trimsuffix(arn, ":*")}:*"]
      },
      {
        Sid      = "FrontendParameters"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter", "ssm:GetParameters"]
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.frontend_parameter_prefix}/*"
      },
      # 配置し終えた commit。次のデプロイは、この commit からの差分で画面を配置し直すかを決める
      {
        Sid      = "FrontendDeployedCommitParameter"
        Effect   = "Allow"
        Action   = "ssm:PutParameter"
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.frontend_parameter_prefix}/deployed-commit"
      },
      # aws s3 sync は、一覧で差分を見て、変わったファイルを置き、なくなったファイルを消す
      {
        Sid      = "FrontendBucketList"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = var.github_deploy.frontend_bucket_arn
      },
      {
        Sid      = "FrontendObjects"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:DeleteObject"]
        Resource = "${var.github_deploy.frontend_bucket_arn}/*"
      },
      {
        Sid      = "CloudFrontInvalidation"
        Effect   = "Allow"
        Action   = ["cloudfront:CreateInvalidation", "cloudfront:GetInvalidation"]
        Resource = var.github_deploy.cloudfront_distribution_arn
      },
      ], length(var.github_deploy.lambda_ecr_repository_arns) == 0 ? [] : [
      {
        Sid    = "EcrPushStepFunctions"
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability",
          "ecr:BatchGetImage",
          "ecr:CompleteLayerUpload",
          "ecr:DescribeImages",
          "ecr:GetDownloadUrlForLayer",
          "ecr:InitiateLayerUpload",
          "ecr:PutImage",
          "ecr:UploadLayerPart",
        ]
        Resource = var.github_deploy.lambda_ecr_repository_arns
      },
    ])
  })
}

# lambroll が関数を作って更新する権限。インラインのポリシーはロールの合計で 10,240 文字までなので、
# 関数の ARN が多いこの部分は管理ポリシーに分ける
resource "aws_iam_policy" "github_deploy_lambda" {
  count       = local.github_deploy_enabled && length(var.github_deploy.lambda_function_names) > 0 ? 1 : 0
  name        = "github-deploy-lambda-${var.env}"
  description = "Deploys the Lambda functions with lambroll from GitHub Actions"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      # lambroll deploy（v1.6.1）が呼ぶ操作。関数がなければ CreateFunction（Publish あり）と CreateAlias、
      # あれば UpdateFunctionConfiguration、UpdateFunctionCode（Publish あり）、UpdateAlias、
      # 古い版の一覧と削除。どちらも GetFunction と GetFunctionConfiguration で状態を待つ。
      # PublishVersion は、Publish を付けた作成と更新で要るかが文書から読み取れないので含める
      {
        Sid    = "LambrollDeploy"
        Effect = "Allow"
        Action = [
          "lambda:CreateAlias",
          "lambda:CreateFunction",
          "lambda:GetFunction",
          "lambda:GetFunctionConfiguration",
          "lambda:ListVersionsByFunction",
          "lambda:PublishVersion",
          "lambda:UpdateAlias",
          "lambda:UpdateFunctionCode",
          "lambda:UpdateFunctionConfiguration",
        ]
        Resource = flatten([
          for name in var.github_deploy.lambda_function_names : [
            "${format(local.github_deploy_arn_prefix, "lambda")}:function:${name}",
            "${format(local.github_deploy_arn_prefix, "lambda")}:function:${name}:*",
          ]
        ])
      },
      # 版を付けた ARN だけに許し、関数そのものは消せないようにする
      {
        Sid    = "LambrollDeleteVersions"
        Effect = "Allow"
        Action = "lambda:DeleteFunction"
        Resource = [
          for name in var.github_deploy.lambda_function_names :
          "${format(local.github_deploy_arn_prefix, "lambda")}:function:${name}:*"
        ]
      },
      # VPC の中に置く関数の作成と設定の更新で、呼び出し元に要る権限（Lambda の文書の VPC の設定の節）
      {
        Sid    = "LambdaVpcRead"
        Effect = "Allow"
        Action = [
          "ec2:DescribeSecurityGroups",
          "ec2:DescribeSubnets",
          "ec2:DescribeVpcs",
          "ec2:GetSecurityGroupsForVpc",
        ]
        Resource = "*"
      },
      {
        Sid    = "PassLambdaRoles"
        Effect = "Allow"
        Action = "iam:PassRole"
        Resource = concat(
          aws_iam_role.attachments_processing[*].arn,
          aws_iam_role.attachments_notify_result[*].arn,
          aws_iam_role.attachments_scan_result[*].arn,
          aws_iam_role.compress_video[*].arn,
          aws_iam_role.avatar_image[*].arn,
        )
        Condition = {
          StringEquals = { "iam:PassedToService" = "lambda.amazonaws.com" }
        }
      },
      {
        Sid      = "LambrollParameters"
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.lambroll_parameter_prefix}/*"
      },
    ]
  })
}

resource "aws_iam_role_policy_attachment" "github_deploy_lambda" {
  count      = length(aws_iam_policy.github_deploy_lambda)
  role       = aws_iam_role.github_deploy[0].name
  policy_arn = aws_iam_policy.github_deploy_lambda[0].arn
}

/************************************************************
GitHub Actions がイメージを読むロール
************************************************************/
# 別のアカウントの環境にデプロイするジョブが、この環境で DB への接続を確かめたイメージのタグを読み、
# そのイメージを取得する。Lambda の関数（添付の処理とプロフィール画像）は、この環境の関数が動かしているイメージを取得する。
# 書き込みの権限は付けない

resource "aws_iam_role" "github_image_source" {
  count       = local.github_image_source_enabled ? 1 : 0
  name        = "github-image-source-${var.env}"
  description = "Reads the verified backend image from GitHub Actions"
  tags = {
    Name = "github-image-source-${var.env}"
  }
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRoleWithWebIdentity"
        Effect    = "Allow"
        Principal = { Federated = aws_iam_openid_connect_provider.github_actions[0].arn }
        Condition = {
          StringEquals = {
            "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
            "token.actions.githubusercontent.com:sub" = local.github_image_source_sub
          }
        }
      }
    ]
  })
}

# ecr:GetAuthorizationToken は、AWS の仕様でリソースを指定できないので、Resource を * にする
#trivy:ignore:AWS-0057
resource "aws_iam_role_policy" "github_image_source" {
  count = local.github_image_source_enabled ? 1 : 0
  name  = "image-source"
  role  = aws_iam_role.github_image_source[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([
      {
        Sid      = "EcrLogin"
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        Sid    = "EcrPull"
        Effect = "Allow"
        Action = [
          "ecr:BatchGetImage",
          "ecr:DescribeImages",
          "ecr:DescribeRepositories",
          "ecr:GetDownloadUrlForLayer",
        ]
        Resource = concat([var.github_image_source.ecr_repository_arn], var.github_image_source.lambda_ecr_repository_arns)
      },
      {
        Sid      = "VerifiedImageTagParameter"
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_image_source.verified_image_tag_parameter_name}"
      },
      ], length(var.github_image_source.lambda_function_names) == 0 ? [] : [
      # 別のアカウントにデプロイするジョブは、この環境の関数の別名 current が指すイメージを写す
      {
        Sid    = "ReadLambdaImage"
        Effect = "Allow"
        Action = "lambda:GetFunction"
        Resource = flatten([
          for name in var.github_image_source.lambda_function_names : [
            "${format(local.github_deploy_arn_prefix, "lambda")}:function:${name}",
            "${format(local.github_deploy_arn_prefix, "lambda")}:function:${name}:*",
          ]
        ])
      },
    ])
  })
}
