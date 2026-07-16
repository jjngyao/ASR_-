# ASR Notes

把多批长录音通过云端说话人转写 API 转换为可追溯的飞书 Markdown 笔记。

系统不会把六小时文本一次性塞给模型，而是保存每一层中间产物：原始 ASR、清洗转写、10 分钟片段笔记、单场摘要和跨录音总笔记。重复运行会复用输入哈希一致的结果。

## 环境要求

- Windows 10/11
- Python 3.11 或更高版本
- `ffmpeg` 和 `ffprobe` 已加入 `PATH`
- 有权使用 `gpt-4o-transcribe-diarize` 和文本模型的 OpenAI API Key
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
OPENAI_API_KEY=你的密钥
ASR_MODEL=gpt-4o-transcribe-diarize
NOTE_MODEL=gpt-5-mini
MAX_AUDIO_CHUNK_MINUTES=15
MAX_API_REQUESTS=100
```

`MAX_API_REQUESTS` 是一次运行中允许发起的新 ASR 与笔记请求总数。命中本地缓存不消耗该额度；达到上限后立即停止，不会静默继续付费。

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
- 说话人切换
- 决策和行动项是否有正确的录音时间戳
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
  logs/transcription-errors.json  单块错误清单
```

最终文件 `workspace/notes/final/feishu-notes.md` 可以直接复制到飞书文档。关键事实、决策和行动项如果没有录音引用，会在写入缓存前被程序拒绝。

## 隐私与安全

- `.env`、`workspace/` 和录音不会被 Git 跟踪。
- 程序只有在传入 `--confirm-cloud-upload` 后才会上传音频。
- 正常 CLI 输出不打印密钥或完整转写。
- 原始 ASR 响应与清洗文本分开保存，术语修订不会覆盖原始证据。

## 开发验证

```powershell
python -m pytest -q
python -m ruff check src tests
python -m compileall -q src tests
```

测试使用假客户端，不会调用真实云端 API。
