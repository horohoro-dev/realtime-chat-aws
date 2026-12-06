#!/usr/bin/env bash
# 画面を配置するかを決め、GITHUB_OUTPUT に deploy（true / false）を書く。
#
# 環境変数で受け取る値:
#   EVENT_NAME                  ワークフローを動かしたイベント。workflow_dispatch なら配置する
#   DEPLOYED_COMMIT_PARAMETER   配置し終えた commit を置く Parameter Store の名前。配置の途中は DEPLOYING_VALUE が入っている
#   DEPLOYING_VALUE             配置の途中を表す値
#   WATCH_PATHS                 差分を見るパス。1行に1つ
set -euo pipefail

get_optional_parameter="$(dirname "$0")/../../scripts/get-optional-parameter.sh"
watch_paths=()
while IFS= read -r path; do
  if [ -n "$path" ]; then
    watch_paths+=("$path")
  fi
done <<< "$WATCH_PATHS"
paths_text="${watch_paths[*]}"

deploy=true
deployed=$("$get_optional_parameter" "$DEPLOYED_COMMIT_PARAMETER")
if [ "$EVENT_NAME" = "workflow_dispatch" ]; then
  echo "手で動かしたので、配置します"
elif [ -z "$deployed" ]; then
  echo "前に配置した commit が Parameter Store にないので、配置します"
elif [ "$deployed" = "$DEPLOYING_VALUE" ]; then
  echo "前の配置が途中で止まったので、配置します"
elif ! git rev-parse --verify --quiet "${deployed}^{commit}" > /dev/null; then
  echo "前に配置した commit $deployed が見つからないので、配置します"
elif git diff --quiet "$deployed" HEAD -- "${watch_paths[@]}"; then
  echo "$deployed から $paths_text が変わっていないので、配置を省きます"
  deploy=false
else
  echo "$deployed から $paths_text のどれかが変わったので、配置します"
fi
echo "deploy=$deploy" >> "$GITHUB_OUTPUT"
