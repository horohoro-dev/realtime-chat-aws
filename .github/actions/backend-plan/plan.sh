#!/usr/bin/env bash
# バックエンドのデプロイで動かす手順を決め、GITHUB_OUTPUT に次の値を書く。
#   deploy                    サービスを更新し、DB への接続を確かめるか（true / false）
#   migration                 マイグレーションを動かすか（true / false）
#   deployed_tag              サービスが動かしているイメージのタグ。deploy が false のときは必ず値が入る
#   fallback_task_definition  DB への接続を確かめ終えたタスク定義の記録がないときに、戻す先にするタスク定義。
#                             サービスのイメージのタグが verified-image-tag と同じときだけ、サービスのタスク定義が入る
#
# 環境変数で受け取る値:
#   EVENT_NAME                          ワークフローを動かしたイベント。workflow_dispatch なら、すべての手順を動かす
#   ECS_CLUSTER、ECS_SERVICE            API のサービス
#   VERIFIED_IMAGE_TAG_PARAMETER        DB への接続を確かめ終えたイメージのタグを置く Parameter Store の名前
#   VERIFIED_TASK_DEFINITION_PARAMETER  DB への接続を確かめ終えたタスク定義の ARN を置く Parameter Store の名前
#   API_CONFIG_PATH                     差分を見る、API のサービスとタスク定義の ecspresso の定義のパス
#   DB_MIGRATOR_CONFIG_PATH             差分を見る、マイグレーションのタスク定義の ecspresso の定義のパス
#
# サービスが動かしているイメージのタグ（commit の SHA の先頭12文字）の commit を、デプロイ済みの commit とする。
# サービスのイメージは、マイグレーションが成功した後にしか入れ替わらないので、その commit までは DB にも反映済み。
# マイグレーションを省いても、DB への接続の確認の migrate --check が、適用していないマイグレーションを見つける
set -euo pipefail

get_optional_parameter="$(dirname "$0")/../../scripts/get-optional-parameter.sh"

# イメージに入るファイル（backend/Dockerfile の COPY）と、API のサービスとタスク定義
image_paths=(
  backend/Dockerfile
  backend/.dockerignore
  backend/manage.py
  backend/config
  backend/apps
  backend/pyproject.toml
  backend/uv.lock
  "$API_CONFIG_PATH"
)
# DB の状態に関わるファイル。settings の INSTALLED_APPS と依存の更新で、動かすマイグレーションが変わりうる
db_paths=(
  ':(glob)backend/apps/*/migrations/**'
  backend/apps/database
  backend/config/settings
  backend/pyproject.toml
  backend/uv.lock
  "$DB_MIGRATOR_CONFIG_PATH"
)

deploy=true
migration=true
deployed=""
fallback=""
td=$(aws ecs describe-services --cluster "$ECS_CLUSTER" --services "$ECS_SERVICE" \
  --query 'services[?status==`ACTIVE`].taskDefinition | [0]' --output text)
if [ "$td" = "None" ]; then
  td=""
fi
if [ -n "$td" ]; then
  image=$(aws ecs describe-task-definition --task-definition "$td" \
    --query 'taskDefinition.containerDefinitions[?name==`app`].image | [0]' --output text)
  deployed="${image##*:}"
fi
verified_td=$("$get_optional_parameter" "$VERIFIED_TASK_DEFINITION_PARAMETER")
verified_tag=$("$get_optional_parameter" "$VERIFIED_IMAGE_TAG_PARAMETER")
td_name="${td##*/}"
verified_td_name="${verified_td##*/}"
echo "サービスのタスク定義: ${td_name:-なし}（イメージのタグ: ${deployed:-なし}）"
echo "DB への接続を確かめ終えたタスク定義: ${verified_td_name:-なし}（イメージのタグ: ${verified_tag:-なし}）"

if [ -n "$td" ] && [ -z "$verified_td" ] && [ "$deployed" = "$verified_tag" ]; then
  fallback="$td"
  echo "確かめ終えたタスク定義の記録がないので、DB への接続の確認に失敗したときは、サービスの今のタスク定義に戻します"
fi

if [ "$EVENT_NAME" = "workflow_dispatch" ]; then
  echo "手で動かしたので、すべての手順を動かします"
elif [ -z "$td" ]; then
  echo "サービスがないので、すべての手順を動かします"
elif [ "$td" != "$verified_td" ]; then
  echo "サービスのタスク定義が、DB への接続を確かめ終えたタスク定義と違うので、すべての手順を動かします"
elif [ "$deployed" != "$verified_tag" ]; then
  echo "サービスのイメージのタグが、DB への接続を確かめ終えたタグと違うので、すべての手順を動かします"
elif ! git rev-parse --verify --quiet "${deployed}^{commit}" > /dev/null; then
  echo "サービスのイメージのタグ $deployed の commit が見つからないので、すべての手順を動かします"
elif git diff --quiet "$deployed" HEAD -- "${image_paths[@]}" "${db_paths[@]}"; then
  echo "$deployed からイメージと DB に関わるファイルが変わっていないので、デプロイを省きます"
  deploy=false
  migration=false
else
  echo "$deployed から次のファイルが変わったので、デプロイします"
  git diff --name-only "$deployed" HEAD -- "${image_paths[@]}" "${db_paths[@]}"
  if git diff --quiet "$deployed" HEAD -- "${db_paths[@]}"; then
    echo "DB に関わるファイルは変わっていないので、マイグレーションを省きます"
    migration=false
  fi
fi

{
  echo "deploy=$deploy"
  echo "migration=$migration"
  echo "deployed_tag=$deployed"
  echo "fallback_task_definition=$fallback"
} >> "$GITHUB_OUTPUT"
