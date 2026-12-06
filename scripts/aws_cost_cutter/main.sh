#!/usr/bin/env bash
# 環境の API のタスク、RDS、NAT インスタンスを、手元から止めて動かす。
# 夜間と休日は EventBridge Scheduler が止める（infra/modules/aws/eventbridge_scheduler）。
# 使い方は scripts/aws_cost_cutter/README.md
#
# 対象ごとに失敗を数え、1つが失敗してもほかの対象は続ける。失敗があれば、最後に終了コード 1 で終わる。
# 関数の中の aws コマンドは、失敗したら return 1 で戻る（if の条件の中では set -e が効かないため）
set -uo pipefail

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

failed=()

# 対象を1つ動かす。失敗したら記録して、次の対象に進む
run_target() {
  local label=$1
  shift
  if ! "$@"; then
    echo "失敗しました: $label（ほかの対象は続けます）" >&2
    failed+=("$label")
    return 1
  fi
}

set_ecs_desired_count() {
  local count=$1 found
  # サービスがないとき、describe-services は失敗せずに空の一覧を返す
  found=$(aws ecs describe-services --cluster "$ECS_CLUSTER_NAME" --services "$ECS_SERVICE_NAME" \
    --query 'services[?status==`ACTIVE`].serviceName' --output text) || return 1
  if [[ -z "$found" || "$found" == None ]]; then
    echo "ECS のサービス $ECS_SERVICE_NAME がないので、飛ばします"
    return 0
  fi
  aws ecs update-service --cluster "$ECS_CLUSTER_NAME" --service "$ECS_SERVICE_NAME" \
    --desired-count "$count" > /dev/null || return 1
  echo "ECS のサービス $ECS_SERVICE_NAME のタスク数を $count にしました"
}

verb() {
  if [[ "$1" == stop ]]; then
    echo 止めて
  else
    echo 起動して
  fi
}

# from の状態のときだけ action（stop か start）する。それ以外の状態なら飛ばす
change_rds() {
  local action=$1 from=$2 status
  status=$(aws rds describe-db-instances --db-instance-identifier "$RDS_INSTANCE_NAME" \
    --query 'DBInstances[0].DBInstanceStatus' --output text) || return 1
  if [[ "$status" != "$from" ]]; then
    echo "RDS の $RDS_INSTANCE_NAME は $status なので、飛ばします"
    return 0
  fi
  aws rds "$action-db-instance" --db-instance-identifier "$RDS_INSTANCE_NAME" > /dev/null || return 1
  echo "RDS の $RDS_INSTANCE_NAME を$(verb "$action")います"
}

# 止まっているか動いている NAT インスタンスの ID を、nat_ids に入れる
nat_ids=()
find_nat_instances() {
  local ids
  ids=$(aws ec2 describe-instances \
    --filters "Name=tag:Name,Values=$NAT_INSTANCE_NAME_PATTERN" \
    "Name=instance-state-name,Values=pending,running,stopping,stopped" \
    --query 'Reservations[].Instances[].InstanceId' --output text) || return 1
  read -r -a nat_ids <<< "$ids"
  if [[ ${#nat_ids[@]} -eq 0 ]]; then
    echo "NAT インスタンスが見つからないので、飛ばします"
  fi
}

change_nat() {
  local action=$1 from=$2 id=$3 status
  status=$(aws ec2 describe-instances --instance-ids "$id" \
    --query 'Reservations[0].Instances[0].State.Name' --output text) || return 1
  if [[ "$status" != "$from" ]]; then
    echo "NAT インスタンスの $id は $status なので、飛ばします"
    return 0
  fi
  aws ec2 "$action-instances" --instance-ids "$id" > /dev/null || return 1
  echo "NAT インスタンスの $id を$(verb "$action")います"
}

change_all_nat() {
  local action=$1 from=$2 id
  run_target "NAT インスタンスの一覧" find_nat_instances || return 0
  for id in "${nat_ids[@]}"; do
    run_target "NAT インスタンス $id" change_nat "$action" "$from" "$id"
  done
}

# API のタスクは、起動のときに NAT を通ってイメージとシークレットを取り、DB に接続する
wait_for_rds_and_nat() {
  echo "RDS が使えるようになるのを待ちます（数分から10分ほど）"
  aws rds wait db-instance-available --db-instance-identifier "$RDS_INSTANCE_NAME" || return 1
  if [[ ${#nat_ids[@]} -gt 0 ]]; then
    echo "NAT インスタンスが動くのを待ちます"
    aws ec2 wait instance-running --instance-ids "${nat_ids[@]}" || return 1
  fi
}

confirm() {
  local answer
  read -r -p "続けますか？（yes/no）: " answer
  if [[ "$answer" != yes ]]; then
    echo "やめました"
    exit 0
  fi
}

finish() {
  if [[ ${#failed[@]} -gt 0 ]]; then
    echo "次の対象が失敗しました。上のエラーを見てください" >&2
    printf -- '- %s\n' "${failed[@]}" >&2
    exit 1
  fi
  exit 0
}

echo "AWS のプロファイル: $AWS_PROFILE"
# ログインの期限が切れていると、すべての対象が失敗するので、始める前に止める
if ! aws sts get-caller-identity > /dev/null; then
  echo "AWS にログインできていません。次のコマンドでログインしてから、もう一度動かしてください" >&2
  echo "  aws sso login --profile $AWS_PROFILE" >&2
  exit 1
fi

if [[ "$MODE" == down ]]; then
  echo "次のリソースを止めます"
  echo "- ECS のサービス: $ECS_SERVICE_NAME（$ECS_CLUSTER_NAME）のタスク数を 0"
  echo "- RDS: $RDS_INSTANCE_NAME"
  echo "- NAT インスタンス: $NAT_INSTANCE_NAME_PATTERN"
  confirm

  run_target "ECS のサービス $ECS_SERVICE_NAME" set_ecs_desired_count 0
  run_target "RDS $RDS_INSTANCE_NAME" change_rds stop available
  change_all_nat stop running
  finish
fi

echo "次のリソースを起動します"
echo "- RDS: $RDS_INSTANCE_NAME"
echo "- NAT インスタンス: $NAT_INSTANCE_NAME_PATTERN"
if [[ "$WITH_ECS" == true ]]; then
  echo "- ECS のサービス: $ECS_SERVICE_NAME（$ECS_CLUSTER_NAME）のタスク数を $DESIRED_COUNT（RDS と NAT の起動を待ってから）"
fi
confirm

run_target "RDS $RDS_INSTANCE_NAME" change_rds start stopped
change_all_nat start stopped

if [[ "$WITH_ECS" == true ]]; then
  if [[ ${#failed[@]} -gt 0 ]]; then
    echo "RDS か NAT インスタンスの起動に失敗したので、ECS のタスクは起動しません" >&2
    failed+=("ECS のサービス $ECS_SERVICE_NAME（起動していない）")
  elif run_target "RDS と NAT インスタンスの起動の待ち" wait_for_rds_and_nat; then
    run_target "ECS のサービス $ECS_SERVICE_NAME" set_ecs_desired_count "$DESIRED_COUNT"
  fi
fi
finish
