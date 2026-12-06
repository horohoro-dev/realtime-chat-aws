#!/usr/bin/env bash
# PR に Codex のレビューかコメントが付くまで待ち、いちばん新しいものを出す。
# 使い方: .claude/scripts/wait-codex-review.sh <PR の番号> [この時刻より後のものだけを見る（ISO 8601、既定は PR を作った時刻）] [待つ上限の秒数（既定 1200）]
# Codex のボットは、ログイン名に codex が入る Bot のアカウントとして探す。
# 終了コード:
#   0 Codex のレビューかコメントがあった
#   2 上限まで何もなく、Codex のリアクション（👀 など）もない
#   3 上限まで何もないが、Codex のリアクションがある（レビューの途中）
set -euo pipefail

pr="$1"
repo="horohoro-dev/realtime-chat-aws"
since="${2:-$(gh api "repos/${repo}/pulls/${pr}" --jq .created_at)}"
timeout="${3:-1200}"
interval=60
bot='select(.user.type == "Bot" and (.user.login | test("codex")))'

latest() {
  {
    gh api --paginate "repos/${repo}/pulls/${pr}/reviews" \
      --jq ".[] | ${bot} | select(.submitted_at > \"${since}\") | [.submitted_at, \"review\", .user.login, (.body | gsub(\"\\n\"; \" \") | .[0:300])] | @tsv"
    gh api --paginate "repos/${repo}/issues/${pr}/comments" \
      --jq ".[] | ${bot} | select(.created_at > \"${since}\") | [.created_at, \"comment\", .user.login, (.body | gsub(\"\\n\"; \" \") | .[0:300])] | @tsv"
  } | sort | tail -n 1
}

elapsed=0
while :; do
  found=$(latest)
  if [ -n "${found}" ]; then
    echo "${found}"
    exit 0
  fi
  if [ "${elapsed}" -ge "${timeout}" ]; then
    break
  fi
  sleep "${interval}"
  elapsed=$((elapsed + interval))
done

reactions=$(gh api --paginate "repos/${repo}/issues/${pr}/reactions" --jq ".[] | ${bot} | .content")
if [ -n "${reactions}" ]; then
  echo "Codex のレビューもコメントもまだない。Codex のリアクション: ${reactions//$'\n'/ }"
  exit 3
fi
echo "Codex のレビューもコメントもリアクションもない"
exit 2
