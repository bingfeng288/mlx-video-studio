#!/usr/bin/env bash
# 把当前仓库的 HEAD 推到 CNB 的 main（与 GitHub 保持同一 commit）。
# 用法: ./scripts/push_cnb.sh [repo-slug] [branch]
# 说明见 docs/CNB_PUSH.md
set -euo pipefail

REPO="${1:-OPT-2026/mlx-video-studio}"
BRANCH="${2:-main}"
HOST="cnb.cool"
USER_NAME="cnb.cwoZS3jDwGA"

# 找到仓库根目录，允许从任意子目录调用
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# 1) 登录态检查：cnb status 退出码恒为 0，必须看输出文本
if ! cnb status 2>&1 | grep -q '已登录'; then
  echo "ERROR: CNB 未登录。先执行 cnb login 或重新连接 CNB 连接器。" >&2
  exit 1
fi

# 2) 从 ~/.cnb/token 读 access_token（不打印）
TOKEN="$(python3 - <<'PY'
import json, pathlib, sys
try:
    d = json.loads((pathlib.Path.home() / '.cnb/token').read_text())
    print(d['auths']['cnb.cool']['access_token'])
except Exception as e:
    print(f'ERROR: 读取 CNB token 失败: {e}', file=sys.stderr)
    sys.exit(1)
PY
)"

URL="https://${USER_NAME}:${TOKEN}@${HOST}/${REPO}.git"
LOCAL_HEAD="$(git rev-parse HEAD)"
echo "[push_cnb] repo=$REPO branch=$BRANCH commit=${LOCAL_HEAD:0:7}"

# 3) 推送。credential.helper= 覆盖全局 store，避免 token 明文落盘
#    输出过滤 token，防止意外回显
GIT_TERMINAL_PROMPT=0 git -c credential.helper= push "$URL" "HEAD:refs/heads/${BRANCH}" 2>&1 \
  | sed -E "s/${TOKEN}/<TOKEN>/g"

# 4) 核验：远端 hash 必须与本地 HEAD 一致
REMOTE_HEAD="$(GIT_TERMINAL_PROMPT=0 git -c credential.helper= ls-remote "$URL" "refs/heads/${BRANCH}" 2>/dev/null | awk '{print $1}')"
if [[ "$REMOTE_HEAD" != "$LOCAL_HEAD" ]]; then
  echo "ERROR: 远端 hash 与本地不一致: remote=$REMOTE_HEAD local=$LOCAL_HEAD" >&2
  exit 2
fi
echo "[push_cnb] OK: 远端 ${BRANCH} = ${LOCAL_HEAD} (与本地一致)"

# 5) 顺带报告 GitHub 侧 hash，便于三方比对（不阻塞）
GH_HEAD="$(gh api "repos/bingfeng288/mlx-video-studio/git/ref/heads/${BRANCH}" --jq .object.sha 2>/dev/null || true)"
if [[ -n "$GH_HEAD" ]]; then
  if [[ "$GH_HEAD" == "$LOCAL_HEAD" ]]; then
    echo "[push_cnb] GitHub ${BRANCH} = ${GH_HEAD}，三方一致"
  else
    echo "[push_cnb] WARN: GitHub hash 不同，需另行推送: $GH_HEAD" >&2
  fi
fi
