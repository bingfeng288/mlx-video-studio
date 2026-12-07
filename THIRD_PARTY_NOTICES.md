# 第三方组件与许可证

本工具链依赖下列第三方组件。各自的许可证与原作者权利归其所有。

| 组件 | 来源 | 许可证 | 说明 |
|---|---|---|---|
| mlx-video-gen | github.com/garvitkhurana/mlx-video-gen | MIT | 上游引擎，`generate.py` 由本仓库补丁修改；原始 LICENSE 版权归 Garvit Khurana (2026) |
| Wan2.2-TI2V-5B | huggingface.co/Wan-AI/Wan2.2-TI2V-5B | Apache-2.0 | 视频生成主体权重，可商用 |
| Z-Image Turbo | huggingface.co/Tongyi-MAI/Z-Image-Turbo | Apache-2.0 | 首帧图像模型 |
| Z-Image-Turbo-mflux-4bit | huggingface.co/filipstrand/Z-Image-Turbo-mflux-4bit | 见上游仓库 | mflux 4bit 转换版 |
| mflux / mlx-video / MLX | PyPI | 见各自发布页 | 运行时依赖 |
| google/umt5-xxl | huggingface.co/google/umt5-xxl | Apache-2.0 | 文本编码器 tokenizer |

## ⚠️ 商用风险：Turbo LoRA 无许可证声明

以下两个仓库经核实**均无许可证声明**——无 license 元数据、无 LICENSE 文件、无商用条款：

- `Kijai/WanVideo_comfy`（本工具链使用的 `Wan22_TI2V_5B_Turbo_lora_rank_64_fp16.safetensors` 来源）
- `quanhaol/Wan2.2-TI2V-5B-Turbo`（上游蒸馏 LoRA）

这意味着 4 步 Turbo 蒸馏这一关键加速能力**不能默认可商用**。若用于商业投放，需先联系原作者确认授权，或改用有明确许可的采样配置（代价是速度下降）。

本仓库不重新分发上述任何权重文件，仅提供下载与使用脚本。使用者需自行遵守各模型的许可证与当地法律。
