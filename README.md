# ASR 录音笔记

把多批长录音通过 MiMo 云端 ASR 转换为文本，再使用 DeepSeek 生成带思维导图、表格和证据引用的飞书 Markdown 笔记。

系统不会把六小时文本一次性塞给模型，而是保存每一层中间产物：原始 ASR、清洗转写、10 分钟片段笔记、单场摘要和跨录音总笔记。重复运行会复用输入哈希一致的结果。

## 环境要求

- Windows 10/11
- Python 3.11 或更高版本
- `ffmpeg` 和 `ffprobe` 已加入 `PATH`
- 有权使用小米 MiMo `mimo-v2.5-asr` 的 API Key
- 有权使用 DeepSeek `deepseek-v4-pro` 的 API Key
- 录音内容允许上传到所选云服务

## 安装

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

编辑 `.env`：

```dotenv
MIMO_API_KEY=你的_MiMo_密钥
DEEPSEEK_API_KEY=你的_DeepSeek_密钥
MIMO_BASE_URL=https://api.xiaomimimo.com/v1
DEEPSEEK_BASE_URL=https://api.deepseek.com
ASR_MODEL=mimo-v2.5-asr
NOTE_MODEL=deepseek-v4-pro
MAX_AUDIO_CHUNK_MINUTES=5
MAX_API_REQUESTS=150
```

两枚密钥不能混用，也不要写入源码或提交到 Git。`MAX_API_REQUESTS` 是一次运行中允许发起的新 ASR、笔记、修正和审稿请求总数。默认 150 次可覆盖六小时录音的正常路径（约 113 次）并保留少量修正余量；命中本地缓存不消耗该额度，达到上限后立即停止，不会静默继续付费。

## 准备录音

首次运行命令后会创建 `workspace/audio`。也可以手动创建并把录音放入其中：

```powershell
New-Item -ItemType Directory -Force workspace\audio
Copy-Item 'D:\录音\*.mp3' workspace\audio
```

支持 `wav`、`mp3`、`m4a`、`mp4`、`mpeg`、`mpga`、`ogg`、`webm` 和 `flac`。内容哈希相同的重复文件只处理一次。

如果有固定术语，把 [examples/glossary.json](examples/glossary.json) 复制到 `workspace/glossary/glossary.json` 后修改：

```powershell
New-Item -ItemType Directory -Force workspace\glossary
Copy-Item examples\glossary.json workspace\glossary\glossary.json
```

## 推荐执行流程

先检查本机环境：

```powershell
asr-notes doctor
```

先跑 20 分钟代表性样本：

```powershell
asr-notes run --sample-minutes 20 --confirm-cloud-upload
```

检查以下内容：

- 人名、公司名和专业术语
- 数字与日期
- MiMo 转写是否存在明显漏字或截断
- 疑似多人交叠但无法区分说话人的内容
- 决策和行动项是否引用了正确的 5 分钟录音块范围
- 思维导图层级和表格维度是否忠于录音内容
- `workspace/logs/transcription-errors.json` 是否存在失败块

样本确认后再跑全部录音：

```powershell
asr-notes run --confirm-cloud-upload
```

程序中断后重复执行同一命令即可。已经保存的原始 ASR 和输入哈希一致的笔记不会重复请求。

## 分阶段命令

```powershell
asr-notes inventory
asr-notes transcribe --sample-minutes 20 --confirm-cloud-upload
asr-notes summarize
asr-notes render
```

## 产物位置

```text
workspace/
  audio/                         原始录音
  audio_chunks/                  上传用 WAV 分块
  manifests/inventory.json       录音哈希、时长和稳定 ID
  transcripts/raw/               云端 ASR 原始响应，不覆盖
  transcripts/clean/             术语清洗结果和复核标记
  notes/segments/                片段笔记
  notes/recordings/              单场录音摘要
  notes/final/final.json          最终结构化笔记
  notes/final/feishu-notes.md     飞书 Markdown
  notes/attempts/                 DeepSeek 初稿和修正稿
  notes/reviews/                  确定性错误和最终审稿结果
  logs/transcription-errors.json  单块错误清单
```

最终文件 `workspace/notes/final/feishu-notes.md` 可以直接复制到飞书文档。它包含 Mermaid 思维导图、可读缩进树和内容驱动的 Markdown 表格。关键事实、决策和行动项如果没有录音引用，会在写入缓存前被程序拒绝。

MiMo 正式 ASR 接口不提供逐句时间戳、置信度和说话人标签，因此本项目只承诺 5 分钟音频块级回查，并使用 `speaker_id=UNKNOWN`，不会伪造更精确的信息。

DeepSeek 输出先经过本地确定性校验。失败时最多调用两次修正角色；最终总笔记还会固定调用一次独立审稿角色，审稿发现问题时再调用一次受约束修正。上述额外调用会增加少量费用和处理时间，但每次调用都受 `MAX_API_REQUESTS` 约束并留有可审计记录。

## 隐私与安全

- `.env`、`workspace/` 和录音不会被 Git 跟踪。
- 程序只有在传入 `--confirm-cloud-upload` 后才会上传音频。
- 正常 CLI 输出不打印密钥或完整转写。
- 原始 MiMo 响应与清洗文本分开保存，术语修订不会覆盖原始证据。
- 初稿、修正稿和审稿记录不保存任何 API Key。

## 开发验证

```powershell
python -m pytest -q
python -m ruff check src tests
python -m compileall -q src tests
```

测试使用假客户端，不会调用真实云端 API。
