#!/usr/bin/env bash
# 使い方: prune-frontend-assets.sh <バケット> <dist のディレクトリ> <残す日数>
#
# 画面のバケットの assets/ のうち、今の dist/assets にないファイルを、日をおいて消す。
# 古い index.html を開いている画面は、その index.html が指す assets/ のファイルを後から読むので、
# なくなったファイルをすぐには消さない。
#
# 1. dist/assets にないファイルを初めて見つけたら、_deploy/superseded/<キー> に空の印を置く
# 2. 印を置いてから <残す日数> 日たったら、ファイルと印を消す
# 3. dist/assets に戻ってきたファイルと、もうないファイルの印は消す
#
# 印の時刻は S3 の LastModified を使う。ファイルの LastModified はアップロードの時刻で、
# dist からなくなった時刻ではないので、日数の起点にできない。
set -euo pipefail

bucket=$1
dist=$2
keep_days=$3

marker_prefix=_deploy/superseded/
cutoff=$(date -u -d "-${keep_days} days" +%Y-%m-%dT%H:%M:%S)

# キーと LastModified をタブ区切りで1行ずつ出す。何もないとき、aws は None の1行を出す。
# 一覧を取れなかったときは、印を変えずにここで止まる
list_objects() {
  aws s3api list-objects-v2 --bucket "$bucket" --prefix "$1" \
    --query 'Contents[].[Key,LastModified]' --output text
}
marker_list=$(list_objects "$marker_prefix")
asset_list=$(list_objects assets/)
dist_list=$(cd "$dist/assets" && find . -type f)

declare -A current=()
while IFS= read -r file; do
  if [ -n "$file" ]; then
    current["assets/${file#./}"]=1
  fi
done <<< "$dist_list"

declare -A marked=()
while IFS=$'\t' read -r key modified; do
  if [ -n "$key" ] && [ "$key" != None ]; then
    marked["${key#"$marker_prefix"}"]=$modified
  fi
done <<< "$marker_list"

declare -A stored=()
while IFS=$'\t' read -r key _; do
  if [ -z "$key" ] || [ "$key" = None ]; then
    continue
  fi
  stored["$key"]=1
  if [ -n "${current[$key]:-}" ]; then
    continue
  fi
  if [ -z "${marked[$key]:-}" ]; then
    echo "dist からなくなったので、印を置きます: $key"
    aws s3api put-object --bucket "$bucket" --key "$marker_prefix$key" > /dev/null
  elif [[ "${marked[$key]}" < "$cutoff" ]]; then
    echo "dist からなくなって ${keep_days} 日たったので、消します: $key"
    aws s3 rm "s3://$bucket/$key" > /dev/null
    aws s3 rm "s3://$bucket/$marker_prefix$key" > /dev/null
  fi
done <<< "$asset_list"

for key in "${!marked[@]}"; do
  if [ -n "${current[$key]:-}" ] || [ -z "${stored[$key]:-}" ]; then
    echo "いらなくなった印を消します: $key"
    aws s3 rm "s3://$bucket/$marker_prefix$key" > /dev/null
  fi
done
