#!/usr/bin/env bash
# PR の指定の commit への Codex のレビューが終わるまで待ち、結果を出す。
# 使い方: .claude/scripts/wait-codex-review.sh <PR の番号> [commit（既定は PR の今の head）] [待つ上限の秒数（既定 1200）]
#
# Codex は、レビューを始めると PR に「Codex Review Summary」のコメント
# （<!-- codex-pull-request-review-summary -->）を1つ付け、レビューのたびにそれを書き換える。
# コメントの中の <!-- codex-review-state:v1 {...} --> の code_review に、
# レビューした commit（commit_sha）、状態（status。running、completed など）、
# 指摘の有無（has_any_findings）が入る。このスクリプトはこの状態で判断する。
# 指摘があれば PR のレビューを書き、なければ 👍 のリアクションを付ける。
#
# 出力: 1行目に「status=<状態> has_any_findings=<true|false|null> commit=<commit>」
# 終了コード:
#   0 指定の commit のレビューが completed になった
#   1 指定の commit のレビューが running と completed 以外の状態で終わった（失敗、使用量の上限など）
#   2 上限まで、指定の commit のレビューが始まらなかった
#   3 上限まで、指定の commit のレビューが running のまま
set -euo pipefail

pr="$1"
repo="horohoro-dev/realtime-chat-aws"
sha="${2:-$(gh api "repos/${repo}/pulls/${pr}" --jq .head.sha)}"
timeout="${3:-1200}"
interval=30

state() {
  gh api --paginate "repos/${repo}/issues/${pr}/comments" \
    --jq '.[] | select(.user.type == "Bot" and (.user.login | test("codex"))) | select(.body | contains("codex-pull-request-review-summary")) | .body' \
    | grep -o 'codex-review-state:v1 {.*} --' \
    | tail -n 1 \
    | sed -e 's/^codex-review-state:v1 //' -e 's/ --$//' \
    | jq -c '.code_review' || true
}

elapsed=0
while :; do
  current=$(state)
  if [ -n "${current}" ] && [ "$(jq -r .commit_sha <<<"${current}")" = "${sha}" ]; then
    status=$(jq -r .status <<<"${current}")
    findings=$(jq -r .has_any_findings <<<"${current}")
    if [ "${status}" != "running" ]; then
      echo "status=${status} has_any_findings=${findings} commit=${sha}"
      [ "${status}" = "completed" ] && exit 0
      exit 1
    fi
    started=1
  fi
  if [ "${elapsed}" -ge "${timeout}" ]; then
    break
  fi
  sleep "${interval}"
  elapsed=$((elapsed + interval))
done

if [ "${started:-0}" = 1 ]; then
  echo "status=running has_any_findings=null commit=${sha}"
  exit 3
fi
echo "status=none has_any_findings=null commit=${sha}"
exit 2
