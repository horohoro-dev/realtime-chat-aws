#!/usr/bin/env bash
# まとまりのフォルダの中で、更新する Lambda の関数の名前を JSON の配列で標準出力に出す（例: ["avatar-image"]）。
# 関数は、まとまりのフォルダの直下で Dockerfile のあるフォルダで、名前はそのフォルダの名前。
#
# 次のときは、まとまりの関数をすべて出す。
# - すべてを更新するかどうかが true
# - 前の commit が空か、すべて 0（ブランチを作った push など、前の commit がない）
# - 前の commit から今の commit までに、ワークフローのファイルが変わった
# それ以外は、前の commit から今の commit までにフォルダの中のファイルが変わった関数だけを出す。変わった関数がなければ [] を出す
#
# 使い方: changed-functions.sh <まとまりのフォルダ> <前の commit> <今の commit> <ワークフローのファイルのパス> <すべてを更新するか（true か false）>
set -euo pipefail

group_dir="${1%/}"
before="$2"
after="$3"
workflow_file="$4"
update_all="$5"

functions=()
for dockerfile in "$group_dir"/*/Dockerfile; do
  [ -f "$dockerfile" ] || continue
  function_dir="${dockerfile%/Dockerfile}"
  functions+=("${function_dir##*/}")
done

to_json() {
  if [ "$#" -eq 0 ]; then
    echo '[]'
  else
    printf '%s\n' "$@" | jq -R . | jq -cs .
  fi
}

if [ "$update_all" = "true" ] || [[ "$before" =~ ^0*$ ]]; then
  to_json "${functions[@]}"
  exit 0
fi

changed_files=$(git diff --name-only "$before" "$after")

if grep -qxF "$workflow_file" <<< "$changed_files"; then
  to_json "${functions[@]}"
  exit 0
fi

changed=()
for function in "${functions[@]}"; do
  if ! git diff --quiet "$before" "$after" -- "$group_dir/$function"; then
    changed+=("$function")
  fi
done
to_json "${changed[@]}"
