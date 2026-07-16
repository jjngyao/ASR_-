# macOS 操作说明

本文说明如何在一台全新的 Mac 上安装并运行本项目。项目核心代码可以跨平台运行，但 Windows 创建的 Python 虚拟环境不能在 macOS 上继续使用，PowerShell 命令也需要替换为 macOS 的终端命令。

## 一、适用范围

- Apple Silicon Mac（M1、M2、M3、M4 等）和 Intel Mac。
- Python 3.11 或更高版本，推荐 Python 3.12。
- 录音内容允许上传到 MiMo 和 DeepSeek 云端服务。
- Mac 能够正常访问项目配置的 API 地址。

项目使用 Python、`pathlib`、`ffmpeg` 和 `ffprobe`，源代码没有依赖 Windows 专用 API。

## 二、传输项目时需要注意什么

### 方式 1：通过 Git 获取项目

通过 Git 获取时，以下内容不会随仓库传输：

```text
.env
.venv/
data/
workspace/
```

因此需要在 Mac 上：

1. 重新创建 Python 虚拟环境。
2. 根据 `.env.example` 重新创建 `.env`。
3. 单独、安全地传输录音文件。
4. 如果希望复用已有识别结果，还需要单独传输 `workspace`。

### 方式 2：通过压缩包、移动硬盘或隔空投送

可以传输整个项目文件夹，但请注意：

- 不要使用从 Windows 复制过来的 `.venv`，必须在 Mac 上重新创建。
- `.env` 中含有 API Key，不建议通过不安全的渠道传输；更推荐在 Mac 上重新填写。
- 如果复制了旧的 `workspace`，首次运行前先重新生成录音清单。
- 不要随意删除 `workspace/transcripts/raw` 和 `workspace/notes`，否则可能失去缓存并重复产生云端费用。

## 三、安装 Homebrew

如果 Mac 尚未安装 Homebrew，请按照官方说明安装：

- Homebrew 官方安装说明：<https://docs.brew.sh/Installation>
- Homebrew 官方网站：<https://brew.sh/>

安装完成后检查：

```bash
brew --version
```

如果终端仍提示 `command not found: brew`，请执行 Homebrew 安装结束时显示的 `shellenv` 配置命令，然后重新打开终端。

## 四、安装 Python 和 FFmpeg

执行：

```bash
brew install python@3.12 ffmpeg
```

官方软件包页面：

- Python 3.12：<https://formulae.brew.sh/formula/python@3.12>
- FFmpeg：<https://formulae.brew.sh/formula/ffmpeg.html>

检查安装结果：

```bash
python3.12 --version
ffmpeg -version
ffprobe -version
```

项目要求 Python 3.11 或更高版本。这里固定使用 Python 3.12，是为了让首次部署环境更稳定、明确。

## 五、创建项目运行环境

打开“终端”，进入项目根目录。下面的路径只是示例，请替换为项目的实际位置：

```bash
cd "$HOME/Projects/ASR-text"
```

创建并激活虚拟环境：

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

激活成功后，终端提示符通常会出现 `(.venv)`。

升级安装工具并安装项目：

```bash
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

如果这台 Mac 只用于运行、不需要执行开发测试，也可以安装最小依赖：

```bash
python -m pip install -e .
```

以后每次重新打开终端，都需要先进入项目并激活虚拟环境：

```bash
cd "$HOME/Projects/ASR-text"
source .venv/bin/activate
```

## 六、配置 API Key

复制配置模板：

```bash
cp .env.example .env
```

使用终端编辑：

```bash
nano .env
```

也可以使用任意文本编辑器打开 `.env`。确认其中包含以下配置，但不要把真实 API Key 写入说明文档、源码或 Git 提交：

```dotenv
MIMO_API_KEY=填写_MiMo_API_Key
DEEPSEEK_API_KEY=填写_DeepSeek_API_Key
MIMO_BASE_URL=https://api.xiaomimimo.com/v1
DEEPSEEK_BASE_URL=https://api.deepseek.com
ASR_MODEL=mimo-v2.5-asr
NOTE_MODEL=deepseek-v4-pro
MAX_AUDIO_CHUNK_MINUTES=5
MAX_API_REQUESTS=150
```

在 `nano` 中保存文件：

1. 按 `Control + O`。
2. 按回车确认文件名。
3. 按 `Control + X` 退出。

## 七、检查运行环境

执行：

```bash
asr-notes doctor
```

正常结果应为：

```text
环境检查通过
```

该命令会检查：

- MiMo API Key 是否已配置。
- DeepSeek API Key 是否已配置。
- `ffmpeg` 和 `ffprobe` 是否可执行。
- 默认工作目录是否可写。

## 八、处理新录音

### 1. 准备目录

```bash
mkdir -p data
mkdir -p workspace/audio
```

`data` 用于保存原始录音，程序实际处理的是 `workspace/audio` 中的录音。

### 2. 复制录音

以下路径只是示例：

```bash
cp "$HOME/Downloads/新录音.mp3" "data/新录音.mp3"
cp "data/新录音.mp3" "workspace/audio/新录音.mp3"
```

路径或文件名包含空格、中文时，建议始终使用双引号。

支持的格式：`wav`、`mp3`、`m4a`、`mp4`、`mpeg`、`mpga`、`ogg`、`webm`、`flac`。

### 3. 检查录音清单

```bash
asr-notes inventory
```

清单位于：

```text
workspace/manifests/inventory.json
```

### 4. 首次测试前 20 分钟

如果这是第一次在该 Mac 上运行，建议先测试 20 分钟：

```bash
asr-notes run --sample-minutes 20 --confirm-cloud-upload
```

确认人名、数字、术语、录音截断、思维导图和表格没有明显问题后，再执行完整处理。

### 5. 执行完整处理

```bash
asr-notes run --confirm-cloud-upload
```

程序中断后可以重复执行同一条命令。已经成功保存且输入没有变化的 ASR 和笔记结果会复用缓存。

## 九、查看和复制最终笔记

最终飞书 Markdown 位于：

```text
workspace/notes/final/feishu-notes.md
```

使用 Mac 默认应用打开：

```bash
open "workspace/notes/final/feishu-notes.md"
```

检查无误后，将内容复制到飞书文档。

## 十、为新批次单独生成笔记

如果新录音不应与旧录音合并，可以创建独立工作目录：

```bash
mkdir -p "workspace-batch-20260720/audio"
cp "data/新录音.mp3" "workspace-batch-20260720/audio/新录音.mp3"
asr-notes doctor --workspace "workspace-batch-20260720"
asr-notes inventory --workspace "workspace-batch-20260720"
asr-notes run --workspace "workspace-batch-20260720" --confirm-cloud-upload
```

对应结果位于：

```text
workspace-batch-20260720/notes/final/feishu-notes.md
```

## 十一、迁移 Windows 上的缓存

如果希望在 Mac 上继续使用 Windows 已经生成的转写和笔记缓存，可以复制以下目录：

```text
workspace/audio/
workspace/audio_chunks/
workspace/transcripts/
workspace/notes/
```

复制后进入项目，激活虚拟环境并重新生成清单：

```bash
source .venv/bin/activate
asr-notes inventory
asr-notes run --confirm-cloud-upload
```

重新执行 `inventory` 会把清单中的 Windows 路径更新为 macOS 路径。缓存以录音内容哈希和输入内容为基础；内容、模型和提示词版本没有变化时，可以继续复用相应结果。

如果只传输了源代码，没有传输 `workspace`，Mac 会从头调用云端接口处理录音。

## 十二、请求上限

`.env` 中的 `MAX_API_REQUESTS` 控制单次运行允许发起的新云端请求总数：

```dotenv
MAX_API_REQUESTS=150
```

默认 150 次适合总计约 6 小时录音的正常处理路径。更长的录音可以适当提高，但应预留格式修正和独立审稿所需的请求余量。

粗略估算：

```text
ASR 请求              ≈ 向上取整(新录音总分钟数 ÷ 5)
片段笔记请求          ≈ 向上取整(新录音总分钟数 ÷ 10)
单场摘要请求          ≈ 新录音文件数
最终汇总和独立审稿    ≈ 2
```

建议在正常估算基础上额外预留 20%～30%。达到上限后程序会停止，重复运行时已完成的缓存仍会保留。

## 十三、常见问题

### 1. `command not found: brew`

Homebrew 尚未安装，或者安装后的环境配置尚未生效。按照 Homebrew 官方说明完成安装，并执行安装程序最后提示的 `shellenv` 命令。

### 2. `command not found: python3.12`

执行：

```bash
brew install python@3.12
```

然后重新打开终端并再次检查 `python3.12 --version`。

### 3. `command not found: asr-notes`

通常是虚拟环境尚未激活，或者项目尚未安装：

```bash
cd "$HOME/Projects/ASR-text"
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

### 4. `doctor` 提示找不到 FFmpeg

执行：

```bash
brew install ffmpeg
```

然后检查：

```bash
ffmpeg -version
ffprobe -version
```

### 5. 无权读取桌面、下载或文稿目录

macOS 可能要求终端获得文件访问权限。可以：

- 在系统设置的“隐私与安全性”中允许终端访问相应目录。
- 先使用 Finder 把录音复制到项目的 `data` 目录，再运行命令。

### 6. 网络或 API 请求中断

确认 Mac 可以访问 `.env` 中配置的两个 API 地址，然后重复原来的运行命令。成功完成的步骤会优先复用缓存。

### 7. 新录音没有被处理

检查：

1. 录音是否已经复制到当前工作目录的 `audio` 文件夹。
2. 文件格式是否受支持。
3. `asr-notes inventory` 是否发现该文件。
4. 文件内容是否与已有录音完全相同；相同内容会按哈希去重。

## 十四、安全注意事项

- 只有确认录音允许上传到云端后，才使用 `--confirm-cloud-upload`。
- 不要把 `.env` 提交到 Git，也不要在截图、文档或聊天中展示真实 API Key。
- 不要直接使用 Windows 复制过来的 `.venv`。
- 不要随意清空 `workspace`，否则可能重复调用付费接口。
- 通过移动硬盘或压缩包传输项目时，确认其中是否意外包含 `.env`。

## 十五、最常用命令速查

首次安装：

```bash
brew install python@3.12 ffmpeg
cd "$HOME/Projects/ASR-text"
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
nano .env
asr-notes doctor
```

日常处理新录音：

```bash
cd "$HOME/Projects/ASR-text"
source .venv/bin/activate
cp "$HOME/Downloads/新录音.mp3" "data/新录音.mp3"
cp "data/新录音.mp3" "workspace/audio/新录音.mp3"
asr-notes inventory
asr-notes run --confirm-cloud-upload
open "workspace/notes/final/feishu-notes.md"
```
