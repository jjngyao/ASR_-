# ASR 录音笔记

本项目把同一批次的多份长录音切成不超过 6.5 MiB且不超过 12 分钟、相邻重叠 30 秒的片段，逐片交给 MiMo 云端 ASR，再通过两个相互隔离的 DeepSeek 智能体生成一份带思维导图、表格和证据引用的飞书 Markdown 笔记。

## 工作方式

```text
data/<批次名>/多份录音
  → 6.5 MiB与 12 分钟双上限、30 秒重叠切片
  → 逐片 ASR 和边界文本衔接
  → 清洗分析智能体（逐录音、独立上下文）
  → 汇总写作智能体（先提纲、再按章节检索相关段落）
  → 独立审稿
  → feishu-notes/<批次名>笔记.md
```

一个 `data` 一级子文件夹只生成一份汇总笔记。只有找到可靠重复文本时才删除重叠内容；无法可靠匹配的边界会完整保留并标记人工复核。

## 环境要求与安装

- Python 3.11 或更高版本
- `ffmpeg` 和 `ffprobe` 已加入 `PATH`
- MiMo ASR 与 DeepSeek API Key
- 录音内容允许上传到相应云服务

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

编辑 `.env`，至少配置：

```dotenv
MIMO_API_KEY=你的_MiMo_密钥
DEEPSEEK_API_KEY=你的_DeepSeek_密钥
MIMO_BASE_URL=https://api.xiaomimimo.com/v1
DEEPSEEK_BASE_URL=https://api.deepseek.com
ASR_MODEL=mimo-v2.5-asr
NOTE_MODEL=deepseek-v4-pro
MAX_API_REQUESTS=150
```

不要把真实密钥写入源码、说明文档或 Git。

## 使用方法

把同一份笔记需要覆盖的录音放入同一个文件夹：

```text
data/
  7.11-7.12/
    01.mp3
    02.mp3
```

支持 `wav`、`mp3`、`m4a`、`mp4`、`mpeg`、`mpga`、`ogg`、`webm` 和 `flac`。内容完全相同的文件会按哈希去重。

先检查环境，再明确指定一个批次运行：

```powershell
asr-notes doctor
asr-notes run --source "data/7.11-7.12" --confirm-cloud-upload
```

最终文件为：

```text
feishu-notes/7.11-7.12笔记.md
```

程序中断后重复执行同一条命令即可。输入、模型和提示词版本一致的已完成阶段会复用缓存。

## 产物位置

```text
workspace/ASR_truck/<批次名>/             6.5 MiB 以内的切分音频
workspace/truck_docs/<批次名>/            逐片转写和批次清单
workspace/other/product/<批次名>/
  cleaner/                                清洗智能体产物
  handoffs/                               两个智能体的交接包
  writer/outline.json                     汇总提纲
  writer/sections/                        独立章节草稿
  writer/final.json                       最终结构化笔记
workspace/other/review/<批次名>/          修正和独立审稿记录
workspace/other/logs/<批次名>/            运行状态和错误日志
feishu-notes/<批次名>笔记.md              可复制到飞书的最终笔记
```

MiMo ASR 当前路径不提供可靠的逐句时间戳、置信度或说话人标签，因此证据回查到切片时间范围，系统不会伪造更精细的信息。

## 安全和失败规则

- 只有传入 `--confirm-cloud-upload` 才会上传录音。
- 必须明确传入 `--source`，程序不会自动扫描并上传 `data` 下所有批次。
- 上传前会硬性检查每片不超过 6.5 MiB；任一切片失败时，不进入双智能体阶段，也不生成或覆盖最终笔记。
- MiMo 成功响应但没有文本时，记录为“该切片无可识别语音”并加入人工复核提示，不会虚构转写。
- `.env`、`data/`、`workspace/` 和 `feishu-notes/` 均不应提交到 Git。
- 清洗、写作和审稿都只允许依据录音内容，不得补充外部事实。

## 开发验证

```powershell
python -m pytest -q
python -m ruff check src tests
python -m compileall -q src tests
```

自动化测试使用假客户端，不会调用真实云端 API。
