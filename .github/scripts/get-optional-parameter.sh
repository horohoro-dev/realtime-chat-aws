#!/usr/bin/env bash
# Parameter Store の値を標準出力に出す。パラメーターがないときは何も出さずに成功で終わる。
# ほかのエラー（権限がない、通信の失敗）は、エラーを標準エラーに出して失敗で終わる
#
# 使い方: get-optional-parameter.sh <パラメーターの名前>
set -euo pipefail

name="$1"
error_file=$(mktemp)
trap 'rm -f "$error_file"' EXIT

if value=$(aws ssm get-parameter --name "$name" --query Parameter.Value --output text 2> "$error_file"); then
  printf '%s\n' "$value"
elif grep -q ParameterNotFound "$error_file"; then
  exit 0
else
  cat "$error_file" >&2
  exit 1
fi
