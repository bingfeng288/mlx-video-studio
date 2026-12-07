# MLX Video Studio — Apple Silicon 本地文生视频工具链

把三段各自为政的东西拼成一条可复现的链路：**Z-Image Turbo 4bit 生成首帧 → Wan2.2-TI2V-5B 4bit + Turbo LoRA 生成视频 → ffmpeg 后期配音**。全部在本机 Metal 上跑，不调用任何云 API。

本仓库只放**脚本、文档和补丁**（约 20KB）。模型权重、虚拟环境、生成视频都不在仓库里，按本文自行准备。

## 实测环境

| 项 | 值 |
|---|---|
| 机器 | MacBook Pro M6，12 核 CPU / 12 核 GPU，Metal 4 |
| 内存 | 32GB 统一内存（跑得动，但 swap 峰值 12–13.5GB，建议先重启清 swap） |
| 系统 | macOS 27.2 |
| Python | 3.14（项目 venv） |
| MLX | 0.32.2，`Device(gpu, 0)` 已实测 |
| 磁盘 | 下载 + 转换峰值约 50GB |

MLX 官方文档只认证到 M1–M4；M6 + Metal 4 的 GPU 调度是本机实测补上的空白（4096² 矩阵乘 0.132s）。

## 核心约束（先读这段，能省几小时）

1. **分辨率硬上限 1280×704**。上游 `config.json` 的 `max_area = 901120`，超出的请求会被静默降回；宽高必须整除 32；帧数必须 `4n+1`。
2. **首帧图跟随目标比例**。上游 `i2v_utils.preprocess_image` 是 cover 缩放 + 居中裁剪；首帧与目标比例不一致会把主体裁掉。本仓库的补丁让 `generate.py` 支持 `--width/--height`，`t2v.py` 会把二者同步。
3. **不要用 `tiling=aggressive`**。实测它的 `temporal=32f` 分块把 VAE 解码从 103.5s 拖到 239.9s，反而更慢。用 `auto`。
4. **模型权重下载别信退出码**。国内网络需走镜像，且 `huggingface_hub` 清理临时文件可能中途失败却仍返回 0；按字节数校验才可靠（详见下文）。
5. **tokenizer 必须离线缓存**。`mlx_video` 硬编码从 `google/umt5-xxl` 在线拉 tokenizer，本机代理会 502。

## 安装

### 1. 拉上游仓库并建环境

```bash
mkdir -p ~/AI/t2v && cd ~/AI/t2v
git clone https://github.com/garvitkhurana/mlx-video-gen.git
cd mlx-video-gen
uv sync
```

上游 [mlx-video-gen](https://github.com/garvitkhurana/mlx-video-gen) 是 MIT 许可，commit `ec93cc4`。

### 2. 打本仓库的补丁

把本仓库克隆到任意位置，然后：

```bash
cd ~/AI/t2v/mlx-video-gen
git apply /path/to/mlx-video-studio/patches/generate.patch
```

补丁只改 `generate.py`：给 `make_image` / `make_video` 加宽高参数、新增 `--width/--height`，并把 `mkdir(exist_ok=True)` 改为显式判断（WorkBuddy 的 Python shim 会丢掉 `exist_ok`，其他环境无副作用）。

### 3. 下载权重（约 37.6GB）

**所有命令都要带镜像变量**，否则 `huggingface.co` 主站在国内会超时：

```bash
cd ~/AI/t2v/mlx-video-gen
export HF_ENDPOINT=https://hf-mirror.com

.venv/bin/hf download Kijai/WanVideo_comfy \
  LoRAs/Wan22-Turbo/Wan22_TI2V_5B_Turbo_lora_rank_64_fp16.safetensors \
  --local-dir models/loras
.venv/bin/hf download filipstrand/Z-Image-Turbo-mflux-4bit \
  --local-dir models/Z-Image-Turbo-mflux-4bit
.venv/bin/hf download Wan-AI/Wan2.2-TI2V-5B \
  --local-dir models/Wan2.2-TI2V-5B
```

实测体积：Wan2.2-TI2V-5B **31.85GB**（不是 README 写的 20GB）、Z-Image Turbo 4bit 5.51GB、LoRA 317MB。

**下载后按字节校验，不要信退出码。** 下载中断时 `hf` 会把已下完的分片留在 `.cache/huggingface/download/*.incomplete`；用官方 API 的 `size` 字段做精确字节匹配，匹配唯一的文件用 `os.replace` 原地归位即可，不必重下。缺件改用 `curl -L -o 目标路径` 直连补下（不产生临时文件）。转换必需的 6 个文件：

```
config.json
diffusion_pytorch_model-00001-of-00003.safetensors
diffusion_pytorch_model-00002-of-00003.safetensors
diffusion_pytorch_model-00003-of-00003.safetensors
Wan2.2_VAE.pth
models_t5_umt5-xxl-enc-bf16.pth
```

### 4. 4bit 量化转换（约 2 分钟）

```bash
.venv/bin/python -m mlx_video.models.wan_2.convert \
  --checkpoint-dir models/Wan2.2-TI2V-5B \
  --output-dir models/Wan2.2-TI2V-5B-MLX \
  --quantize --bits 4
```

产物 `models/Wan2.2-TI2V-5B-MLX/` 约 16GiB，含 `config.json` / `model.safetensors` / `t5_encoder.safetensors` / `vae.safetensors`。验证通过后原始 31.85GB 权重可删；**16GiB 转换产物完全自给自足**，删除原始权重不影响任何功能。

### 5. 离线 tokenizer（16MB）

```bash
export HF_ENDPOINT=https://hf-mirror.com
.venv/bin/hf download google/umt5-xxl \
  config.json generation_config.json special_tokens_map.json \
  tokenizer_config.json tokenizer.json spiece.model

HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/python -c \
  "from transformers import AutoTokenizer; print(AutoTokenizer.from_pretrained('google/umt5-xxl'))"
```

### 6. 放脚本

把本仓库的 `t2v.py`、`video_only.py`、`add_audio.py` 复制到 `~/AI/t2v/`（与 `mlx-video-gen/` 同级）。目录结构：

```
~/AI/t2v/
├── t2v.py              # 一键入口（两阶段、分进程）
├── video_only.py       # 视频阶段
├── add_audio.py        # 后期配音
└── mlx-video-gen/
    ├── generate.py     # 已打补丁
    ├── .venv/
    ├── models/
    └── outputs/
```

## 使用

### 一键生成（首帧 + 视频）

```bash
cd ~/AI/t2v
mlx-video-gen/.venv/bin/python t2v.py \
  "A single red maple leaf floating on a calm dark pond, soft morning light, cinematic" \
  --motion "镜头缓慢向前推进，枫叶随水面轻轻晃动，画面中不要出现手或人物。" \
  --seed 2026 --seconds 1.7 --width 512 --height 896 --tiling auto
```

`t2v.py` 参数：

| 参数 | 默认 | 说明 |
|---|---|---|
| `prompt` | 必填 | 首帧主体与场景；中文已实测可用 |
| `--motion` | `The camera slowly pushes in.` | 视频阶段动作描述，建议写明确负向约束 |
| `--seed` | `42` | 同 seed 完全可复现 |
| `--seconds` | `1.7` | 帧数按 `round(seconds*24)//4*4+1` |
| `--width/--height` | `704/1280` | 首帧与视频同步；上限 1280×704、需整除 32 |
| `--tiling` | `auto` | `auto`/`default`/`aggressive`/`none`，**别用 aggressive** |
| `--skip-image --image` | — | 复用已有首帧图，跳过阶段一 |

### 给成片配音

```bash
cd ~/AI/t2v
PY=mlx-video-gen/.venv/bin/python
V=mlx-video-gen/outputs/clip.mp4

# 中文旁白
$PY add_audio.py --video $V --out out_voice.mp4 --text "轻盈自在，随心而动。"

# 自己的音乐（自动循环/截断 + 淡入淡出）
$PY add_audio.py --video $V --out out_bgm.mp4 --bgm ~/Music/track.mp3 --bgm-volume 0.25

# 旁白 + 背景音
$PY add_audio.py --video $V --out out_both.mp4 \
  --text "轻盈自在，随心而动。" --bgm audio/ambient.wav
```

视频流用 `-c:v copy`，**不重编码、画质无损**（实测 41 帧 hash 与原片完全一致）。音轨重采样 48kHz 立体声，输出 AAC 192k，时长差 0.0000s。旁白比片子长时自动 `atempo` 压缩。

**macOS 语音陷阱**：`Tingting` 是内置 zh_CN 语音，可用；`Eddy`/`Sandy`/`Flo` 等新版增强语音虽在 `say -v '?'` 列表里，但未下载时会静默产出 0.01s 空文件。脚本检测到空文件会报错退出。

## 实测性能（M6 / 32GB）

| 配置 | 去噪 | VAE 解码 | 总耗时 |
|---|---|---|---|
| 512×896 / `auto` | 26.3s | 103.5s | **159.5s** |
| 704×1280 / `auto` | 69.5s | 227.3s | 325.5s |
| 1280×704 / `auto` | 55.0s | 212.8s | 309s |
| 512×896 / `aggressive` | 26.6s | 239.9s | 296.6s ❌ |

VAE 解码占总时长约 70%。4bit 量化转换本身 119s。内存峰值 swap 12–13.5GB、free 最低 0.06GiB，未触发 OOM kill，但会颠簸；根治方向是量化 T5 encoder 或把 LoRA 合进量化权重（上游工程改动）。

## 验收用例

| # | 用例 | 判定标准 |
|---|---|---|
| 1 | MLX GPU 调度 | `mx.default_device()` 返回 `Device(gpu, 0)`，不是 CPU fallback |
| 2 | 最小生成 | `ffprobe` 显示 41 帧 / 1.708333s / h264；YAVG 无全黑帧；抽帧无花屏彩条 |
| 3 | 内存边界 | 生成全程无 OOM kill；swap 峰值记录留档（本机约 12–13.5GB，此条不达理想值） |
| 4 | 同 seed 可复现 | 两次 MP4 文件级 md5 相同、逐帧 hash 一致 |
| 5 | 非法入参 | 帧数非 `4n+1` 抛 `AssertionError`；**分辨率非 32 倍数上游会静默向下对齐，不报错** |
| 6 | 中文提示词 | UMT5 roundtrip 正确；中文 prompt 主体不丢、负向约束生效 |
| 7 | 配音无损 | 输出 `1 video + 1 audio`；视频流逐帧 hash 与原片一致；音量非静音（>−91dB） |

## 已知问题

- **语义漂移**：motion prompt 只写「相机缓慢推近」时，模型可能凭空生成一只手；写明确负向约束（「不要出现手或人物」）后消失。首帧闭眼、视频第 0 帧睁眼笑也是同类问题，要锁表情需在 motion 里显式写「保持闭眼、表情不变」。
- **运动幅度小**：1.7s / 41 帧基本只有镜头推近。要明显动作需加时长，但 VAE 解码时间线性增加（5s 片段本机约 8 分钟以上）。
- **模型体积与 README 不符**：官方 Wan 权重 31.85GB，不是上游 README 写的 20GB。

## 许可与商用风险

## 同步到远端仓库

本仓库同时托管在 GitHub 与 CNB，两边保持同一个 commit：

- GitHub：`https://github.com/bingfeng288/mlx-video-studio`（`origin`，直接 `git push`）
- CNB：`https://cnb.cool/OPT-2026/mlx-video-studio`（需走 token 认证，见下）

CNB 建仓/推送不能照搬 GitHub 的做法，完整操作说明见 [docs/CNB_PUSH.md](docs/CNB_PUSH.md)，一键推送脚本为 [`scripts/push_cnb.sh`](scripts/push_cnb.sh)。

## 许可与商用风险

本仓库代码采用 MIT，见 [LICENSE](LICENSE)。第三方组件与许可证见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

⚠️ **商用投放前必须确认**：Wan2.2 本体与 Z-Image Turbo 是 Apache-2.0，但 **Turbo LoRA 所在的 `Kijai/WanVideo_comfy` 及上游 `quanhaol/Wan2.2-TI2V-5B-Turbo` 均无任何许可证声明**（无 license 元数据、无 LICENSE 文件、无商用条款）。不要默认可商用，需联系作者确认。背景音乐素材同样要确认自有版权。
