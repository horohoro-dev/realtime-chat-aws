# 決めた時刻に、ECS のタスク数を 0 にし、RDS と EC2 のインスタンスを止める。別の時刻に起動し、タスク数を戻す。
# ターゲットは AWS の API を直接呼ぶユニバーサルターゲット（arn:aws:scheduler:::aws-sdk:<サービス>:<API>）。
# input のキーは API のパラメーター名で、RDS は DbInstanceIdentifier と書く
locals {
  sdk_target_arn = "arn:aws:scheduler:::aws-sdk:%s"

  ecs_schedules = merge(
    {
      for name in var.ecs.service_names : "ecs-stop-${name}" => {
        description = "Sets the desired count of ${name} to 0"
        cron        = var.cron.stop
        target      = "ecs:updateService"
        input       = { Cluster = var.ecs.cluster_name, Service = name, DesiredCount = 0 }
      }
    },
    {
      for name in var.ecs.service_names : "ecs-start-${name}" => {
        description = "Sets the desired count of ${name} to ${var.ecs.desired_count}"
        cron        = var.cron.start_ecs
        target      = "ecs:updateService"
        input       = { Cluster = var.ecs.cluster_name, Service = name, DesiredCount = var.ecs.desired_count }
      }
    },
  )

  rds_schedules = merge(
    {
      for id in var.rds_instance_identifiers : "rds-stop-${id}" => {
        description = "Stops ${id}"
        cron        = var.cron.stop
        target      = "rds:stopDBInstance"
        input       = { DbInstanceIdentifier = id }
      }
    },
    {
      for id in var.rds_instance_identifiers : "rds-start-${id}" => {
        description = "Starts ${id}"
        cron        = var.cron.start
        target      = "rds:startDBInstance"
        input       = { DbInstanceIdentifier = id }
      }
    },
  )

  ec2_schedules = {
    ec2-stop = {
      description = "Stops the EC2 instances"
      cron        = var.cron.stop
      target      = "ec2:stopInstances"
      input       = { InstanceIds = var.ec2_instance_ids }
    }
    ec2-start = {
      description = "Starts the EC2 instances"
      cron        = var.cron.start
      target      = "ec2:startInstances"
      input       = { InstanceIds = var.ec2_instance_ids }
    }
  }

  schedules = merge(local.ecs_schedules, local.rds_schedules, local.ec2_schedules)
}

resource "aws_scheduler_schedule_group" "main" {
  name = "rc-${var.env}"

  tags = {
    Name = "rc-${var.env}"
  }
}

resource "aws_scheduler_schedule" "main" {
  for_each = local.schedules

  name                         = each.key
  group_name                   = aws_scheduler_schedule_group.main.name
  description                  = each.value.description
  schedule_expression          = each.value.cron
  schedule_expression_timezone = var.timezone

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = format(local.sdk_target_arn, each.value.target)
    role_arn = var.role_arn
    input    = jsonencode(each.value.input)

    # 既に止まっている、起動しているなどの失敗は、やり直しても変わらないので、少なく試して捨てる
    retry_policy {
      maximum_retry_attempts       = 2
      maximum_event_age_in_seconds = 600
    }
  }
}
