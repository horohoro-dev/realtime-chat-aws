#!/usr/bin/env bash
# PR の check run がすべて終わるまで待ち、結果を出す。push した直後に動かす。
# 使い方: .claude/scripts/wait-pr-checks.sh <PR の番号> [待つ上限の秒数（既定 1200）]
# 手元のブランチが PR の head のブランチと同じときは、手元の HEAD の commit を待つ。
# PR の head がその commit になるまでは、push が反映されていないとみなして待つ。
# 違うブランチのとき（develop → main の PR など）は、PR の今の head の commit を待つ。
# 終了コードは、失敗した check run がなければ 0、あれば 1、上限まで終わらなければ 2。
# check run が1つも作られていないうちは、終わったとみなさない。
set -euo pipefail

pr="$1"
timeout="${2:-1200}"
repo="horohoro-dev/realtime-chat-aws"
interval=15

head_ref=$(gh api "repos/${repo}/pulls/${pr}" --jq .head.ref)
branch=$(git branch --show-current)
if [ "${branch}" = "${head_ref}" ]; then
  sha=$(git rev-parse HEAD)
  echo "待つ commit: ${sha}（手元の ${branch} の HEAD）"
else
  sha=$(gh api "repos/${repo}/pulls/${pr}" --jq .head.sha)
  echo "待つ commit: ${sha}（手元のブランチ（${branch:-detached HEAD}）が PR の head の ${head_ref} と違うので、PR の今の head）"
fi

elapsed=0
while :; do
  head=$(gh api "repos/${repo}/pulls/${pr}" --jq .head.sha)
  if [ "${head}" != "${sha}" ]; then
    if [ "${elapsed}" -ge "${timeout}" ]; then
      echo "${timeout} 秒たっても PR #${pr} の head が ${sha} になりません（今は ${head}）"
      exit 2
    fi
    sleep "${interval}"
    elapsed=$((elapsed + interval))
    continue
  fi
  runs=$(gh api "repos/${repo}/commits/${sha}/check-runs?per_page=100" --jq '.check_runs')
  total=$(jq 'length' <<< "${runs}")
  pending=$(jq '[.[] | select(.status != "completed")] | length' <<< "${runs}")
  if [ "${total}" -gt 0 ] && [ "${pending}" -eq 0 ]; then
    break
  fi
  if [ "${elapsed}" -ge "${timeout}" ]; then
    echo "${timeout} 秒たっても終わっていない check run が ${pending} 件あります"
    jq -r '.[] | select(.status != "completed") | "- \(.name)（\(.status)）"' <<< "${runs}"
    exit 2
  fi
  sleep "${interval}"
  elapsed=$((elapsed + interval))
done

jq -r '.[] | select(.conclusion != "skipped") | "\(.conclusion)\t\(.name)\t\(.details_url)"' <<< "${runs}"

failed=$(jq '[.[] | select(.conclusion != "success" and .conclusion != "skipped" and .conclusion != "neutral")] | length' <<< "${runs}")
if [ "${failed}" -gt 0 ]; then
  exit 1
fi
