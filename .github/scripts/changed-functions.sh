#!/usr/bin/env bash
# まとまりのフォルダの中で、更新する Lambda の関数の名前を JSON の配列で標準出力に出す（例: ["avatar-image"]）。
# 関数は、まとまりのフォルダの直下で Dockerfile のあるフォルダで、名前はそのフォルダの名前。
#
# 標準入力から、関数ごとに「関数の名前<TAB>その環境で今動いているイメージの commit」の行を読む。
# commit が分からない関数は、commit を空にするか、行を渡さない。
#
# 次のどれかに当たる関数を出す。どれにも当たらない関数は出さない。更新する関数がなければ [] を出す
# - すべてを更新するかどうかが true
# - 動いている commit が分からない（空、行がない、git にない）
# - 動いている commit が今の commit の祖先でない
# - 動いている commit から今の commit までに、関数のフォルダかワークフローのファイルが変わった
#
# 使い方: changed-functions.sh <まとまりのフォルダ> <今の commit> <ワークフローのファイルのパス> <すべてを更新するか（true か false）> < <関数と commit の行>
set -euo pipefail

group_dir="${1%/}"
current="$2"
workflow_file="$3"
update_all="$4"

declare -A running=()
while IFS=$'\t' read -r name commit || [ -n "${name:-}" ]; do
  if [ -n "$name" ]; then
    running["$name"]="${commit:-}"
  fi
done

functions=()
for dockerfile in "$group_dir"/*/Dockerfile; do
  [ -f "$dockerfile" ] || continue
  function_dir="${dockerfile%/Dockerfile}"
  functions+=("${function_dir##*/}")
done

needs_update() {
  local function="$1"
  local commit="${running[$function]:-}"
  [ "$update_all" = "true" ] && return 0
  [ -n "$commit" ] || return 0
  git rev-parse --verify --quiet "${commit}^{commit}" > /dev/null || return 0
  git merge-base --is-ancestor "$commit" "$current" || return 0
  ! git diff --quiet "$commit" "$current" -- "$group_dir/$function" "$workflow_file"
}

selected=()
for function in "${functions[@]}"; do
  if needs_update "$function"; then
    selected+=("$function")
  fi
done

if [ "${#selected[@]}" -eq 0 ]; then
  echo '[]'
else
  printf '%s\n' "${selected[@]}" | jq -R . | jq -cs .
fi
