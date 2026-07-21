# macOS 操作说明

项目可以在 Apple Silicon 和 Intel Mac 上运行。Windows 创建的 `.venv` 不能复用，必须在 Mac 上重新创建。

## 一、安装环境

先安装 [Homebrew](https://brew.sh/)，然后执行：

```bash
brew install python@3.12 ffmpeg
cd "$HOME/Projects/ASR-text"
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
```

编辑配置：

```bash
nano .env
```

填写 MiMo 和 DeepSeek API Key，保留项目提供的模型及接口配置。不要把真实密钥提交到 Git或发送到不安全渠道。

检查环境：

```bash
asr-notes doctor
```

## 二、准备一批录音

同一份笔记需要覆盖的录音，放在 `data` 下同一个一级子文件夹中：

```bash
mkdir -p "data/7.11-7.12"
cp "$HOME/Downloads/01.mp3" "data/7.11-7.12/01.mp3"
cp "$HOME/Downloads/02.mp3" "data/7.11-7.12/02.mp3"
```

不要再创建或复制到 `workspace/audio`。批次文件夹名称会用于最终笔记名称。

## 三、执行和查看结果

```bash
asr-notes run --source "data/7.11-7.12" --confirm-cloud-upload
open "feishu-notes/7.11-7.12笔记.md"
```

每份录音会切成不超过 6.5 MiB且不超过 12 分钟、相邻重叠 30 秒的片段并逐片转写；同一文件夹内多份录音最终生成一份汇总笔记。笔记阶段依次执行课程规划、分章写作、逐章审稿、全文编辑和全文审稿，章节低于 80 分时只返工该章。

重复运行同一批次不会覆盖旧笔记。例如已有 `7.11-7.12笔记.md` 时，会依次生成 `7.11-7.121笔记.md`、`7.11-7.122笔记.md`。ASR 与清洗缓存会复用，课程规划和写作阶段会重新执行。

程序中断后重复同一命令即可。切分音频和逐片转写分别保存在 `workspace/ASR_truck/7.11-7.12/` 与 `workspace/truck_docs/7.11-7.12/`；课程蓝图、逐章草稿和编辑后全文位于 `workspace/other/product/7.11-7.12/{planner,chapters,editor}/`，逐章及全文审稿位于 `workspace/other/review/7.11-7.12/`，日志位于 `workspace/other/logs/7.11-7.12/`。任一切片失败时不会生成部分笔记，也不会覆盖已有有效笔记。

## 四、传输项目到干净的 Mac

通过 Git 获取项目时，以下内容默认不会传输：

```text
.env
.venv/
data/
workspace/
feishu-notes/
```

因此需要重新创建虚拟环境和 `.env`，并单独、安全地传输录音。如果希望复用 Windows 上的云端结果，需要复制该批次在 `ASR_truck`、`truck_docs` 和 `other` 下的对应目录；不要复制 Windows 的 `.venv`。

## 五、日常新批次速查

```bash
cd "$HOME/Projects/ASR-text"
source .venv/bin/activate
mkdir -p "data/7.20产品会"
cp "$HOME/Downloads/产品会上午.mp3" "data/7.20产品会/产品会上午.mp3"
cp "$HOME/Downloads/产品会下午.mp3" "data/7.20产品会/产品会下午.mp3"
asr-notes run --source "data/7.20产品会" --confirm-cloud-upload
open "feishu-notes/7.20产品会笔记.md"
```

## 六、常见问题

- `command not found: asr-notes`：先 `source .venv/bin/activate`，再重新安装项目。
- 找不到 `ffmpeg`：执行 `brew install ffmpeg`。
- 无权读取“下载”目录：在系统设置的“隐私与安全性”中授权终端，或先用 Finder 把文件放入项目 `data`。
- 网络中断：恢复后重复原命令，不要删除缓存。
- 新录音未处理：确认它位于所指定的 `data/<批次名>` 一级文件夹，且格式受支持。

只有确认录音允许上传到 MiMo 和 DeepSeek 后，才使用 `--confirm-cloud-upload`。
