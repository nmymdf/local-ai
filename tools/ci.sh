#!/bin/bash
# 等最新一次 Windows 測試結束並列出重點：tools/ci.sh 等幾次（一次 10 秒）；完整紀錄在 /tmp/log.txt
cd "$(dirname "$0")/.." || exit 1; H=$(git rev-parse HEAD)
for i in $(seq ${1:-50}); do sleep 10; R=$(gh api "repos/nmymdf/local-ai/actions/runs?head_sha=$H" --jq '.workflow_runs[0]|"\(.id) \(.status) \(.conclusion)"'); case "$R" in *completed*) break;; esac; done
echo "$R"; ID=${R%% *}; gh api repos/nmymdf/local-ai/actions/runs/$ID/jobs --jq '.jobs[0].steps[]|select(.status!="pending")|"\(.name) \(.conclusion)"' | grep -v "Set up\|Post\|actions/"
J=$(gh api repos/nmymdf/local-ai/actions/runs/$ID/jobs --jq '.jobs[0].id'); gh api repos/nmymdf/local-ai/actions/jobs/$J/logs > /tmp/log.txt 2>/dev/null
