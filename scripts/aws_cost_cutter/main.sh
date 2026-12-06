#!/usr/bin/env bash
# 環境の API のタスク、RDS、NAT インスタンスを、手元から止めて動かす。
# 夜間と休日は EventBridge Scheduler が止める（infra/modules/aws/eventbridge_scheduler）。
# 使い方は scripts/aws_cost_cutter/README.md
set -euo pipefail

MODE=${MODE:-}
ENV=${ENV:-stg}
AWS_PROFILE=${AWS_PROFILE:-realtime-chat-$ENV}
AWS_REGION=${AWS_REGION:-ap-northeast-1}
WITH_ECS=${WITH_ECS:-true}
# backend/ecspresso/api/<環境>/ecs-service-def.json の desiredCount と合わせる
DESIRED_COUNT=${DESIRED_COUNT:-1}
export AWS_PROFILE AWS_REGION

# 名前は infra/ と backend/ecspresso/ の定義と合わせる
ECS_CLUSTER_NAME=rc-$ENV
ECS_SERVICE_NAME=rc-api-$ENV
RDS_INSTANCE_NAME=rc-db-$ENV
NAT_INSTANCE_NAME_PATTERN="rc-nat-*-$ENV"

if [[ "$MODE" != up && "$MODE" != down ]]; then
  echo "使い方: MODE=up|down ENV=stg $0" >&2
  exit 2
fi
# prd を止めるかは、まだ決めていない
if [[ "$ENV" != stg ]]; then
  echo "ENV は stg だけを指定できます: $ENV" >&2
  exit 2
fi

ecs_service_exists() {
  local found
  found=$(aws ecs describe-services --cluster "$ECS_CLUSTER_NAME" --services "$ECS_SERVICE_NAME" \
    --query 'services[?status==`ACTIVE`].serviceName' --output text)
  [[ -n "$found" && "$found" != None ]]
}

set_ecs_desired_count() {
  local count=$1
  if ecs_service_exists; then
    aws ecs update-service --cluster "$ECS_CLUSTER_NAME" --service "$ECS_SERVICE_NAME" \
      --desired-count "$count" > /dev/null
    echo "ECS のサービス $ECS_SERVICE_NAME のタスク数を $count にしました"
  else
    echo "ECS のサービス $ECS_SERVICE_NAME がないので、飛ばします"
  fi
}

rds_status() {
  aws rds describe-db-instances --db-instance-identifier "$RDS_INSTANCE_NAME" \
    --query 'DBInstances[0].DBInstanceStatus' --output text
}

# 止まっているか動いている NAT インスタンスの ID を、空白区切りで出す
nat_instance_ids() {
  aws ec2 describe-instances \
    --filters "Name=tag:Name,Values=$NAT_INSTANCE_NAME_PATTERN" \
    "Name=instance-state-name,Values=pending,running,stopping,stopped" \
    --query 'Reservations[].Instances[].InstanceId' --output text
}

nat_status() {
  aws ec2 describe-instances --instance-ids "$1" \
    --query 'Reservations[0].Instances[0].State.Name' --output text
}

confirm() {
  local answer
  read -r -p "続けますか？（yes/no）: " answer
  if [[ "$answer" != yes ]]; then
    echo "やめました"
    exit 0
  fi
}

echo "AWS のプロファイル: $AWS_PROFILE"
if [[ "$MODE" == down ]]; then
  echo "次のリソースを止めます"
  echo "- ECS のサービス: $ECS_SERVICE_NAME（$ECS_CLUSTER_NAME）のタスク数を 0"
  echo "- RDS: $RDS_INSTANCE_NAME"
  echo "- NAT インスタンス: $NAT_INSTANCE_NAME_PATTERN"
  confirm

  set_ecs_desired_count 0

  status=$(rds_status)
  if [[ "$status" == available ]]; then
    aws rds stop-db-instance --db-instance-identifier "$RDS_INSTANCE_NAME" > /dev/null
    echo "RDS の $RDS_INSTANCE_NAME を止めています"
  else
    echo "RDS の $RDS_INSTANCE_NAME は $status なので、飛ばします"
  fi

  read -r -a nat_ids <<< "$(nat_instance_ids)"
  for id in "${nat_ids[@]}"; do
    status=$(nat_status "$id")
    if [[ "$status" == running ]]; then
      aws ec2 stop-instances --instance-ids "$id" > /dev/null
      echo "NAT インスタンスの $id を止めています"
    else
      echo "NAT インスタンスの $id は $status なので、飛ばします"
    fi
  done
  exit 0
fi

echo "次のリソースを起動します"
echo "- RDS: $RDS_INSTANCE_NAME"
echo "- NAT インスタンス: $NAT_INSTANCE_NAME_PATTERN"
if [[ "$WITH_ECS" == true ]]; then
  echo "- ECS のサービス: $ECS_SERVICE_NAME（$ECS_CLUSTER_NAME）のタスク数を $DESIRED_COUNT（RDS と NAT の起動を待ってから）"
fi
confirm

status=$(rds_status)
if [[ "$status" == stopped ]]; then
  aws rds start-db-instance --db-instance-identifier "$RDS_INSTANCE_NAME" > /dev/null
  echo "RDS の $RDS_INSTANCE_NAME を起動しています"
else
  echo "RDS の $RDS_INSTANCE_NAME は $status なので、飛ばします"
fi

read -r -a nat_ids <<< "$(nat_instance_ids)"
for id in "${nat_ids[@]}"; do
  status=$(nat_status "$id")
  if [[ "$status" == stopped ]]; then
    aws ec2 start-instances --instance-ids "$id" > /dev/null
    echo "NAT インスタンスの $id を起動しています"
  else
    echo "NAT インスタンスの $id は $status なので、飛ばします"
  fi
done

if [[ "$WITH_ECS" != true ]]; then
  exit 0
fi

# API のタスクは、起動のときに NAT を通ってイメージとシークレットを取り、DB に接続する
echo "RDS が使えるようになるのを待ちます（数分から10分ほど）"
aws rds wait db-instance-available --db-instance-identifier "$RDS_INSTANCE_NAME"
if [[ ${#nat_ids[@]} -gt 0 ]]; then
  echo "NAT インスタンスが動くのを待ちます"
  aws ec2 wait instance-running --instance-ids "${nat_ids[@]}"
fi
set_ecs_desired_count "$DESIRED_COUNT"
