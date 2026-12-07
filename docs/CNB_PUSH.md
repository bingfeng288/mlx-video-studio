# CNB 推送操作说明（照着做即可）

本仓库同时托管在 GitHub 和 CNB。两边保持**同一个 commit hash**，不是各自重新提交。

- GitHub：`https://github.com/bingfeng288/mlx-video-studio`
- CNB：`https://cnb.cool/OPT-2026/mlx-video-studio`

GitHub 用现成的 `origin`（SSH）正常 `git push` 即可。CNB 不能照搬 GitHub 那套，下面说明原因和正确做法。

## 为什么 CNB 要走特殊流程

三个坑，逐个说清根因：

| 坑 | 现象 | 根因 |
|---|---|---|
| CLI 建仓失败 | `cnb repositories create-repo ...` 返回 `403 / errcode 10025`，提示 `Application "cnb_cli" is missing required scopes: group-resource:rw` | 组织下建仓属于服务端定义的高风险操作，只允许账号本人操作，CLI 应用拿不到这个 scope。**不是登录失效，不要重连/重新授权 CLI**（重连也拿不到）。个人命名空间建仓返回 404，同样走不通 |
| credential helper 不可用 | `cnb git-credential get` 输入 `host=cnb.cool` 返回 `unknown host: cnb.cool` | 该 helper 按内网实例 host 匹配，不认公网的 `cnb.cool`，不能配成 git 的 credential helper |
| token 落盘风险 | 全局 `credential.helper=store` 会把明文密码写进 `~/.git-credentials` | 必须用 `git -c credential.helper=` 在单次命令里覆盖掉 |

结论：**建仓只能本人在网页做一次；建好之后的推送用 OAuth token 拼一次性 URL 完成。**

## 步骤 1：建仓（仅首次，本人操作）

1. 打开 `https://cnb.cool`，进入 `OPT-2026` 组织。
2. 新建仓库，名称 `mlx-video-studio`，可见性 **Public**。
3. **不要勾选**「初始化 README / .gitignore / LICENSE」——否则远端会先产生一个 commit，本地首次 push 会因非快进而被拒。

验证建仓成功：

```bash
cnb repositories get-by-id --repo OPT-2026/mlx-video-studio 2>&1 | grep -E 'status:|path:|visibility_level:'
# 期望：status: 200 / path: OPT-2026/mlx-video-studio / visibility_level: Public
```

## 步骤 2：推送（每次更新都照这个来）

仓库里已有 `scripts/push_cnb.sh`，**直接跑脚本**最省事：

```bash
cd /path/to/mlx-video-studio
./scripts/push_cnb.sh
```

默认推 `main`，参数可覆盖：

```bash
./scripts/push_cnb.sh OPT-2026/mlx-video-studio main
```

脚本做四件事：从 `~/.cnb/token` 读 token → 拼一次性 URL → 单次覆盖 credential helper 后 push → 用 `ls-remote` 核对远端 hash 与本地 HEAD 一致。token 全程只在 shell 变量里，不写入 `.git/config`、不写入 `~/.git-credentials`。

### 等价的手敲命令（想理解原理时看这段）

```bash
# 1) 读 token（注意：这里没有把 token 打印出来）
TOKEN=$(python3 -c "import json,pathlib; print(json.loads((pathlib.Path.home()/'.cnb/token').read_text())['auths']['cnb.cool']['access_token'])")
U=cnb.cwoZS3jDwGA
REPO=OPT-2026/mlx-video-studio
URL="https://$U:$TOKEN@cnb.cool/$REPO.git"

# 2) 推送：credential.helper= 是关键，覆盖全局 store，防止 token 落盘
GIT_TERMINAL_PROMPT=0 git -c credential.helper= push "$URL" HEAD:refs/heads/main

# 3) 核验远端 hash
GIT_TERMINAL_PROMPT=0 git -c credential.helper= ls-remote "$URL" refs/heads/main
```

要点：

- `origin` 保持指向 GitHub，**不要改成 CNB**；CNB 用一次性 URL，不写入 remote 配置。
- `HEAD:refs/heads/main` 是显式推到 main，避免分支名歧义。
- 命令里的 token 用变量引用，不要手打进 shell 历史。

## 步骤 3：验证（判定标准）

必须三项全过才算推成功，不能只看退出码：

```bash
# ① 三方 hash 一致
git rev-parse HEAD                                    # 本地
gh api repos/bingfeng288/mlx-video-studio/git/ref/heads/main --jq .object.sha   # GitHub
cnb git list-branches --repo OPT-2026/mlx-video-studio -v | grep -A2 '"name": "main"'  # CNB

# ② CNB 远端确实收到文件（按 sha 查提交详情）
cnb git get-commit --repo OPT-2026/mlx-video-studio --ref <上一步的sha> -v \
  | grep -E '"path"|"status"'

# ③ 网页目视
# https://cnb.cool/OPT-2026/mlx-video-studio
```

判定：三个 hash 字符串完全相同；`get-commit` 输出里每个文件都有 `"status": "add"` 或 `"modified"`；网页能看到同名文件。

## 坑位与边界

- **空仓库 `ls-remote` 返回空是正常的**。新建仓库 0 分支，`git ls-remote ... HEAD` 退出码仍是 0、stdout 0 行——这是认证成功的表现，不是失败。判断要看退出码，不要看有没有输出。
- **别用退出码判断 `cnb status` 登录态**。它未登录时退出码同样是 0，要看输出文本是否含「✅ 已登录。」。
- **token 结构**：`~/.cnb/token` 是 JSON，路径为 `auths["cnb.cool"]["access_token"]`；过期时 `cnb status` 会自动用 `refresh_token` 续期，所以推送前先跑一次 `cnb status` 是好的。
- **多实例**：如果存在私有化 CNB，`cnb.cool` 这段要改成对应域名，token 的 key 也随之变化；用 `cnb status --host <域名> --debug` 确认当前生效实例。
- **建仓失败时不要反复重试 CLI**。403 是权限设计，不是网络抖动，重试无意义；直接走网页建仓。
- **本机全局 `credential.helper=store`**：这是导致 token 明文落盘的根源，脚本用 `git -c credential.helper=` 单次覆盖，不需要改全局配置（改全局会影响其他仓库）。
- **历史明文 token 检查**：脚本本身不写 `~/.git-credentials`，但如果你以前手动配置过 CNB 的 git 凭据，那里可能已经存了一份明文 token。检查（脱敏，不打印 token）：

  ```bash
  python3 - <<'PY'
  from pathlib import Path
  for i, line in enumerate((Path.home()/'.git-credentials').read_text().splitlines(), 1):
      if 'cnb.cool' in line:
          import re
          m = re.match(r'https?://([^:]*):([^@]*)@([^/]+)', line)
          print(f'行{i}: host={m.group(3)} user={m.group(1)} token长度={len(m.group(2))}')
  PY
  ```

  若确认是废弃/重复凭据，手动删除对应行即可（删除前确认该 token 未被其他自动化使用）。token 泄露后应在 CNB 网页撤销并重新生成。

## 本次实测记录（2026-12-08）

- 建仓：CLI 403（errcode 10025），改为本人在网页创建，一次成功。
- 推送：`git push` 退出码 0，`* [new branch] main -> main`。
- 核验：本地 / GitHub / CNB 三方 hash 均为 `a27ea4e73847322731c2693c63b5706961270219`；CNB API 显示 8 个文件全部 `add`。
- 副作用检查：`.git/config` 的 `origin` 仍为 `git@github.com:bingfeng288/mlx-video-studio.git`，未写入 token。
