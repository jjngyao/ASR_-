# ASR 录音笔记

把一批长录音自动转换为结构清晰、可直接复制到飞书的 Markdown 课程笔记。

本项目会先把录音安全切片并交给 MiMo 转写，再使用 DeepSeek 清洗、规划、分章写作和审稿。你只需要把同一批录音放进一个文件夹，然后执行一条命令。

## 你会得到什么

假设录音放在：

```text
data/7.11-7.12/
  01.mp3
  02.mp3
```

运行完成后会生成：

```text
feishu-notes/7.11-7.12笔记.md
```

一个 `data` 下的一级子文件夹代表一个批次，同一批次中的多份录音会汇总成一份笔记。批次文件夹的名称会直接用于最终文件名。

处理流程如下：

```text
扫描录音并按文件哈希去重
  → 转为 48 kbps、单声道、16 kHz MP3 切片
  → 每片不超过 6.5 MiB、最长 12 分钟、相邻重叠 30 秒
  → MiMo 逐片转写并保守合并重叠文本
  → DeepSeek 逐录音清洗和建立内容索引
  → 规划课程结构并分章写作
  → 逐章审稿、全文编辑和全文审稿
  → 输出飞书 Markdown 笔记
```

## 开始前准备

请先确认以下条件：

- Python 3.11 或更高版本；
- 已安装 `ffmpeg`，并且 `ffmpeg`、`ffprobe` 可以在终端中直接运行；
- 已准备 MiMo API Key 和 DeepSeek API Key；
- 已确认录音可以上传到云端处理；
- 磁盘有足够空间保存切片、转写、缓存和最终笔记。

支持的录音格式：

```text
wav、mp3、m4a、mp4、mpeg、mpga、ogg、webm、flac
```

> [!IMPORTANT]
> 原始音频会上传给 MiMo，转写文本及后续结构化内容会发送给 DeepSeek。只有确认内容允许上传后，才能使用 `--confirm-cloud-upload`。

## Windows：从零开始

以下命令使用 PowerShell。示例项目路径为 `D:\My_projects\ASR-text`；如果你的项目位于其他位置，请替换成自己的路径。

### 1. 进入项目

```powershell
Set-Location 'D:\My_projects\ASR-text'
```

### 2. 创建并激活虚拟环境

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

如果 PowerShell 阻止激活脚本，可只对当前窗口临时放行，然后重新激活：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

激活成功后，命令行开头通常会显示 `(.venv)`。

### 3. 安装项目

```powershell
python -m pip install -e ".[dev]"
```

### 4. 创建并填写配置

```powershell
Copy-Item -LiteralPath '.env.example' -Destination '.env'
notepad '.env'
```

在打开的 `.env` 中至少填写：

```dotenv
MIMO_API_KEY=你的_MiMo_API_Key
DEEPSEEK_API_KEY=你的_DeepSeek_API_Key
```

其他配置已经在 `.env.example` 中提供默认值。保存文件后回到 PowerShell。

### 5. 检查环境

```powershell
asr-notes doctor
```

看到 `环境检查通过` 后，即可处理录音。

### 6. 创建第一批录音

下面以 `7.11-7.12` 为批次名。请把示例录音路径替换成你电脑上的真实路径。

```powershell
New-Item -ItemType Directory -Force 'data\7.11-7.12'
Copy-Item -LiteralPath 'D:\录音\01.mp3' -Destination 'data\7.11-7.12\01.mp3'
Copy-Item -LiteralPath 'D:\录音\02.mp3' -Destination 'data\7.11-7.12\02.mp3'
```

### 7. 执行整批处理

```powershell
asr-notes run --source 'data/7.11-7.12' --confirm-cloud-upload
```

### 8. 打开最终笔记

```powershell
notepad 'feishu-notes\7.11-7.12笔记.md'
```

## macOS：从零开始

以下命令使用 macOS 的 Terminal。示例项目路径为 `$HOME/Projects/ASR-text`；如果你的项目位于其他位置，请替换成自己的路径。

Windows 创建的 `.venv` 不能复制到 macOS 使用，必须在 Mac 上重新创建。

### 1. 安装 Python 和 FFmpeg

先安装 [Homebrew](https://brew.sh/)，然后运行：

```bash
brew install python@3.12 ffmpeg
```

### 2. 进入项目

```bash
cd "$HOME/Projects/ASR-text"
```

### 3. 创建并激活虚拟环境

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

激活成功后，命令行开头通常会显示 `(.venv)`。

### 4. 安装项目

```bash
python -m pip install -e ".[dev]"
```

### 5. 创建并填写配置

```bash
cp .env.example .env
nano .env
```

在 `.env` 中至少填写：

```dotenv
MIMO_API_KEY=你的_MiMo_API_Key
DEEPSEEK_API_KEY=你的_DeepSeek_API_Key
```

按 `Control + O` 保存，按回车确认，再按 `Control + X` 退出。

### 6. 检查环境

```bash
asr-notes doctor
```

看到 `环境检查通过` 后，即可处理录音。

### 7. 创建第一批录音

下面以 `7.11-7.12` 为批次名。请把示例录音路径替换成你电脑上的真实路径。

```bash
mkdir -p "data/7.11-7.12"
cp "$HOME/Downloads/01.mp3" "data/7.11-7.12/01.mp3"
cp "$HOME/Downloads/02.mp3" "data/7.11-7.12/02.mp3"
```

### 8. 执行整批处理

```bash
asr-notes run --source "data/7.11-7.12" --confirm-cloud-upload
```

### 9. 打开最终笔记

```bash
open "feishu-notes/7.11-7.12笔记.md"
```

## 配置项说明

`.env.example` 已提供当前默认配置。普通用户通常只需要填写两个 API Key，其他项目保持不变：

```dotenv
MIMO_BASE_URL=https://api.xiaomimimo.com/v1
DEEPSEEK_BASE_URL=https://api.deepseek.com
ASR_MODEL=mimo-v2.5-asr
NOTE_MODEL=deepseek-v4-pro
MAX_AUDIO_CHUNK_MINUTES=5
MAX_API_REQUESTS=300
```

当前推荐的 `asr-notes run` 批次流程使用“不超过 6.5 MiB且最长 12 分钟”的固定切片策略。`MAX_AUDIO_CHUNK_MINUTES` 供旧的分阶段 `transcribe` 流程使用，第一次使用本项目时无需修改。

## 以后如何处理新录音

每次处理新录音，只需要重复以下三步：

1. 在 `data` 下新建一个一级子文件夹；
2. 把需要汇总成同一份笔记的录音放进去；
3. 使用该文件夹作为 `--source` 运行。

例如新批次名为 `7.20产品会`。

Windows PowerShell：

```powershell
New-Item -ItemType Directory -Force 'data\7.20产品会'
Copy-Item -LiteralPath 'D:\录音\产品会上午.mp3' -Destination 'data\7.20产品会\产品会上午.mp3'
Copy-Item -LiteralPath 'D:\录音\产品会下午.mp3' -Destination 'data\7.20产品会\产品会下午.mp3'
asr-notes run --source 'data/7.20产品会' --confirm-cloud-upload
notepad 'feishu-notes\7.20产品会笔记.md'
```

macOS：

```bash
mkdir -p "data/7.20产品会"
cp "$HOME/Downloads/产品会上午.mp3" "data/7.20产品会/产品会上午.mp3"
cp "$HOME/Downloads/产品会下午.mp3" "data/7.20产品会/产品会下午.mp3"
asr-notes run --source "data/7.20产品会" --confirm-cloud-upload
open "feishu-notes/7.20产品会笔记.md"
```

批次文件夹必须直接位于 `data` 下，不能再嵌套一层。文件夹名称不能是 `.` 或 `..`，不能以空格或句点结尾，也不能包含以下字符：

```text
< > : " / \ | ? *
```

## 中断、失败和重复运行

### 程序中断或网络恢复后

不要删除缓存，直接重复原来的命令：

```text
asr-notes run --source "data/<批次名>" --confirm-cloud-upload
```

输入文件、模型、提示词和阶段参数没有变化时，程序会复用匹配的转写及智能体缓存。未完成的课程生成还会根据流水线状态复用已经通过审稿的章节。

### 任一切片转写失败时

程序会记录错误并停止，不会生成一份看似完整的部分笔记，也不会覆盖已有笔记。解决网络、密钥、额度或音频问题后，重复原命令即可。

### 重复处理一个已经成功的批次

已有笔记不会被覆盖，新的结果会依次命名为：

```text
feishu-notes/7.11-7.12笔记.md
feishu-notes/7.11-7.121笔记.md
feishu-notes/7.11-7.122笔记.md
```

成功完成后再次运行会生成一份新成品。匹配的前置缓存仍可复用，但课程规划、分章写作和审稿可能重新调用付费接口。

## 文件都保存在哪里

以批次 `7.11-7.12` 为例：

```text
data/7.11-7.12/                         原始录音
workspace/ASR_truck/7.11-7.12/          处理后的音频切片
workspace/truck_docs/7.11-7.12/         逐片转写和切片清单
workspace/other/product/7.11-7.12/
  inventory.json                        去重后的录音清单
  cleaner/                              逐录音清洗结果
  handoffs/                             清洗阶段交接信息
  writer/outline.json                   跨录音内容提纲
  writer/sections/                      按提纲整理的章节输入
  planner/blueprint.json                课程蓝图
  chapters/                             通过审稿的章节草稿
  editor/final.json                     编辑后的最终结构化文档
workspace/other/review/7.11-7.12/        模型尝试、逐章及全文审稿记录
workspace/other/logs/7.11-7.12/          流水线状态和错误日志
feishu-notes/7.11-7.12笔记.md            最终飞书 Markdown 笔记
```

不要随意删除 `workspace` 中已经完成的产物，否则可能失去恢复能力，并重复调用付费接口。

## 如何检查结果

建议打开最终笔记后检查：

- 是否覆盖该批次内全部录音的有效主题；
- 人名、产品名、数字、日期、结论和行动项是否正确；
- 是否存在明显截断、漏字、错字或重复内容；
- 章节是否由浅入深，并同时覆盖概念原理和项目实践；
- 表格、提示框和图表是否确实帮助理解；
- 通用知识补充是否明确标记为 `💡 拓展知识`，而不是伪装成录音原话；
- 是否包含术语速查、易混概念辨析、复盘清单和自测题；
- 是否仍有需要人工确认的内容。

进一步排查时可以检查：

```text
workspace/other/logs/<批次名>/pipeline-status.json
workspace/other/logs/<批次名>/transcription-errors.json
workspace/truck_docs/<批次名>/manifest.json
```

正常完成时，`pipeline-status.json` 的状态应为 `complete`，`transcription-errors.json` 应为 `[]`。

## 安全和费用控制

- 只有传入 `--confirm-cloud-upload` 才会开始云端批次处理；
- 不要把真实 API Key 写入源码、README、截图、聊天记录或 Git；
- `.env`、`.venv/`、`data/`、`workspace/` 和 `feishu-notes/` 已被 `.gitignore` 排除；
- 默认 `MAX_API_REQUESTS=300`，用于限制单次运行的云端请求总量；
- 内容完全相同的录音会按 SHA-256 哈希去重；
- MiMo 当前流程没有可靠的逐句时间戳、置信度或说话人标签，程序不会伪造这些信息；
- 笔记正文事实和讲师观点以录音为依据；允许补充帮助理解的通用知识，但必须标记为 `💡 拓展知识`。

## 常见问题

### `asr-notes` 命令不存在

先确认虚拟环境已激活，再重新安装项目：

```text
python -m pip install -e ".[dev]"
```

### `doctor` 提示找不到 `ffmpeg` 或 `ffprobe`

- Windows：安装 FFmpeg，并把其 `bin` 目录加入 `PATH`，然后重新打开 PowerShell；
- macOS：执行 `brew install ffmpeg`。

### `doctor` 提示缺少 API Key

确认项目根目录存在 `.env`，并且下面两项已经填写且没有多余引号：

```dotenv
MIMO_API_KEY=实际密钥
DEEPSEEK_API_KEY=实际密钥
```

### 提示 `--source 必须是 data 的一级子文件夹`

确保目录结构是：

```text
项目根目录/data/<批次名>/<录音文件>
```

运行命令时也要位于项目根目录。

### 提示没有支持的音频文件

确认录音直接位于批次文件夹中，格式属于支持列表，并且不是放在更深的子文件夹里。

### macOS 无权读取“下载”目录

在“系统设置 → 隐私与安全性”中授权 Terminal，或先用 Finder 把录音复制到项目的 `data/<批次名>`。

### 网络中断、API 限流或请求额度不足

先解决网络、账户额度或接口限制，再重复完全相同的运行命令。不要先删除 `workspace`。

## 开发与验证

安装开发依赖后运行：

```text
python -m pytest -q
python -m ruff check src tests
python -m compileall -q src tests
```

自动化测试使用假客户端，不会调用真实 MiMo 或 DeepSeek API。

查看全部命令：

```text
asr-notes --help
```
