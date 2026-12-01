# CodexProbe 操作手册

本项目在 Codex 与模型服务之间放置本地录制代理，记录每次模型请求、响应、
工具调用和后续结果。工具实际由 Codex 执行，代理不执行命令，也不伪造模型回答。

已测试环境：Windows、Codex CLI 0.172.0、Ollama 0.40.19、RTX 3060 12GB。
示例使用 Qwen3 8B；显存需求会随模型量化、上下文长度和其他应用占用而变化。

本文命令用于 **Windows CMD / Anaconda Prompt**。不要把 Python 多行代码直接
粘贴到 CMD。项目路径不同时，请替换下面的绝对路径。

## 1. 目录与入口

| 路径 | 用途 |
|---|---|
| `src/codex_probe/` | 核心包、配置、透传、SSE、日志验证器与 schema |
| `configs/` | 模型后端 JSON 配置、Ollama Modelfile |
| `scripts/` | Windows 启动器、日志验证命令 |
| `examples/` | API 演示、mock、任务准备与独立验证、日志检查 |
| `examples/sample_logs/` | 可直接导入 HTML 查看器的合成日志 |
| `experiments/` | 可选模型探测、格式约束与请求适配实验 |
| `tests/` | Python 与 HTML 查看器测试 |
| `tools/log_viewer.html` | 离线日志查看器 |
| `docs/` | 本操作手册 |
| `locallogs/` | 本机原始调用日志、控制台和运行状态，不提交 |
| `examples/recorded_cases/` | 准备公开的双模型加法案例及脱敏日志 |
| `examples/runs/` | 每次编码测试生成的工作目录 |
| `local-codex-home/` | 本地模型路线使用的独立 Codex 配置与会话状态 |

新文档使用 `scripts/*.cmd` 和 `python -m experiments.模块名`。
旧的 `examples/run_*.cmd` 和实验 Python 入口保留为兼容包装，已有命令仍可使用。
首次了解 Python API 可以阅读 `examples/quickstart.py`。

## 2. 安装

在项目根目录操作：

```bat
cd /d C:\work\codex-probe
conda activate codex-probe
python -m pip install -e .
codex --version
ollama --version
```

如果尚无 Conda 环境，可以先 `conda create -n codex-probe python=3.13`，
再激活、安装。也可使用 Python 3.11+ 的 venv：

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
```

后续 `python` 必须来自安装过该项目的环境。找不到模块时先检查
`where python`；也可以直接使用 `.venv\Scripts\python.exe`。
Ollama 是独立程序，不安装在 Conda 环境中。安装来源：
https://ollama.com/download/windows 。Codex CLI 也需预先安装。

`uv.lock` 可用于具备 uv 的环境执行 `uv sync --frozen`；普通
`pip install -e .` 使用 pyproject 中的依赖范围，不自动读取 uv.lock。

## 3. 公开 API 与配置

```python
from codex_probe import ProxyRecorder

recorder = ProxyRecorder({
    "backend_url": "http://127.0.0.1:11435/v1",
    "backend_name": "local-qwen",
    "wire_api": "responses",
    "seed": None,
    "listen_port": 8135,
    "log_dir": "locallogs",
    "read_timeout_s": 600,
})
endpoint = recorder.start()
# 在另一个进程中让 Codex 使用 endpoint；任务结束后：
calls = recorder.stop()
```

`start()` 返回可用的 `/v1` 地址；每个实例代表一次录制。`stop()` 返回按请求
到达顺序排列的 `list[dict]`。一次 Codex 实验对应一次代理启动，便于区分会话。

`wire_api` 接受 `responses`、`chat`、`chat_completions`（归一化为 chat）或 null。
它是协议声明，不把接口互相转换；真正路由保持客户端路径。声明不符会记入
`warnings`。Codex 自身仍需正确配置 provider 的 `wire_api`。

`seed` 接受整数或 null，保存为实验元数据。代理不注入、不覆盖请求里的 seed，
不会因此保证模型输出确定。新日志分别记录配置 seed、请求 seed 和未注入状态。

## 4. 本地模型：启动三个终端

### 4.1 首次准备模型

只需在模型尚未创建时运行：

```bat
ollama pull qwen3:8b
ollama create qwen3-codex-local -f configs\Modelfile.qwen3-codex
```

别名使用 16384 上下文、4096 输出预算。Codex 的上下文参数只是客户端预算，
不能替代服务端 Modelfile 设置。实际 GPU 驻留、窗口可用 `ollama ps` 检查。

### 4.2 终端 A：本地 Ollama

```bat
cd /d C:\work\codex-probe
scripts\run_ollama_jinja.cmd
```

确认 `OLLAMA_GO_TEMPLATE:false` 和 `Listening on 127.0.0.1:11435`，保持窗口运行。
该脚本只设置当前服务进程的变量，未永久修改系统环境。此模板设置解决了本机
Qwen3 在首次工具结果之后返回空 output 的问题，但不保证所有模型版本都适用。

### 4.3 终端 B：原始录制代理

```bat
cd /d C:\work\codex-probe
conda activate codex-probe
python examples/run_proxy.py configs/ollama-qwen-jinja.json
```

确认监听 `127.0.0.1:8135/v1`，上游 `127.0.0.1:11435/v1`。记下打印的日志路径。
**成功复现不使用 `experiments.qwen_tool_adapter`**，避免把请求适配当成忠实透传。

### 4.4 终端 C：交互式 Codex

指定一个已经存在的代码目录。以下使用已有 `my_demo`；新用户可以先运行
`mkdir examples\runs\my_demo`。已有目录不要删除或清空。

```bat
cd /d C:\work\codex-probe
conda activate codex-probe
set "CODEX_HOME=C:\work\codex-probe\local-codex-home"
if not exist "%CODEX_HOME%" mkdir "%CODEX_HOME%"
```

完整启动命令：

```bat
codex -C "C:\work\codex-probe\examples\runs\my_demo" -m qwen3-codex-local -c "model_provider='codex_probe'" -c "model_providers.codex_probe.name='Local Qwen via CodexProbe'" -c "model_providers.codex_probe.base_url='http://127.0.0.1:8135/v1'" -c "model_providers.codex_probe.wire_api='responses'" -c "model_providers.codex_probe.requires_openai_auth=false" -c "model_providers.codex_probe.supports_websockets=false" -c "model_context_window=16384" -c "model_reasoning_effort='none'" -c "web_search='disabled'" --sandbox workspace-write
```

这里没有 `exec`，因此进入交互界面。`/status` 应显示本地模型和 codex_probe。
`/model` 菜单不一定收录自定义模型；以实际激活配置和日志为准。
首次运行可能要求设置 Windows 沙箱。保留沙箱保护；不要为了通过实验而禁用它。

`CODEX_HOME` 存配置和会话，不存模型，也不是工作目录。`-C` 才是代码目录。
用绝对路径可以避免从 `my_demo` 等子目录启动时拼错相对路径。

先发 `Reply exactly LOCAL_QWEN_OK. Do not use tools.` 检查连接，再提出编码任务。
模型可能生成错误的 Shell 命令或错误宣称成功，必须独立复测。

## 5. 标准编码任务复现

终端 A/B 保持运行；为本次实验重启终端 B 的代理以取得独立日志。
终端 C 在项目根目录运行：

```bat
python examples/prepare_coding_task.py
```

脚本自动创建新目录、运行失败基线、保存 `baseline.json` 和测试文件 SHA256。
预期为四个测试中三个失败。新目录用于避免复用已修复答案，并非日常开发必须
每次新建项目。

复制它打印的目录名，替换下一条中的 `实际新目录名`：

```bat
scripts\run_qwen_task.cmd examples\runs\实际新目录名 qwen3-codex-local 16384
python examples/verify_coding_task.py examples/runs/实际新目录名
```

脚本以非交互 `codex exec` 运行。成功必须同时满足：

- 原始基线退出码 1；修复后四个测试全部通过。
- `test_file_unchanged: true`，`verified_fix: true`。
- 日志中存在结构化工具调用与后续匹配结果，且真实执行输出支持成功。

启动提示提供了 PowerShell 语法指导，但不提供具体 old/new 修复表达式。
这是带操作指导的小型修复实验，不能称为无引导的一般编码能力评估。

## 6. 切换 OpenAI 后端

### 6.1 已有 ChatGPT 账号登录（已实际验证）

先退出旧 Codex，停止终端 B 的本地代理。模型服务可以保留，不会被此路线使用。

终端 B：

```bat
python examples/account_proxy.py
```

上游应为 `https://chatgpt.com/backend-api/codex`。
终端 C 清除本地配置目录覆盖，恢复已有登录：

```bat
set "CODEX_HOME="
codex -C "C:\work\codex-probe\examples\runs\my_demo" -m gpt-6.1-sol -c "model_provider='codex_probe'" -c "model_providers.codex_probe.name='OpenAI via CodexProbe'" -c "model_providers.codex_probe.base_url='http://127.0.0.1:8135/v1'" -c "model_providers.codex_probe.wire_api='responses'" -c "model_providers.codex_probe.requires_openai_auth=true" -c "model_providers.codex_probe.supports_websockets=false" --sandbox workspace-write
```

示例模型是该账号此前调用成功的模型；若权限或目录变化，请选实际可用模型。
可以发送 `请实际调用命令工具执行 echo TOOL_PROBE_OK_7391，报告 stdout 和退出码`。
真正成功应有执行记录，而不是只在回答中打印命令或 JSON。

### 6.2 OpenAI API key（配置已验证，尚无真实 API-key 调用证据）

终端 B 设置自己的 key 后启动；不要把 key 写进仓库：

```bat
set "OPENAI_API_KEY=替换为你自己的密钥"
python examples/run_proxy.py configs/openai-api.json
```

上游为 `https://api.openai.com/v1`。Codex 的 base_url 仍指向 8135，选择 API
账号可用模型，并把 `requires_openai_auth` 设为 false；认证由代理环境变量添加。
不能把 ChatGPT-account 实验声称为 API-key 实验。

## 7. 停止录制、验证和查看日志

Codex 退出后在代理终端按 Ctrl+C，等待结束。只结束模型生成不代表录制文件已完整。
在项目根目录执行，使用代理实际打印的文件名：

```bat
python scripts/validate_log.py locallogs/实际文件名.jsonl
python examples/inspect_session.py locallogs/实际文件名.jsonl
python examples/view_log.py locallogs/实际文件名.jsonl
python examples/inspect_latency.py locallogs/实际文件名.jsonl
start "" tools\log_viewer.html
```

HTML 点击“选择日志文件”，可多选并切换，或拖入文件。查看交互输入、工具参数、
退出码和完整原始记录；搜索和筛选均在浏览器本地完成。
仓库附 `examples/sample_logs/synthetic_session.jsonl` 可直接演示查看器，
但它是合成数据，不能充当真实模型成功证据。

Schema 验证检查结构、必填类型、Base64、请求内容与原字节的一致性，以及会话
内序号唯一连续。允许并发造成的物理行乱序，也允许合法记录的 HTTP/传输失败。
`valid: true` 不代表任务成功。项目验证器只支持随包 schema 所用的关键字，
不是通用 JSON Schema 引擎。

## 8. 自动化测试和 mock 演示

```bat
python -m unittest discover -s tests -v
node tests/test_log_viewer.cjs examples/sample_logs/synthetic_session.jsonl
python scripts/validate_log.py examples/sample_logs/synthetic_session.jsonl
```

Python 当前 46 项测试；Node 仅用于开发测试，HTML 日常查看无需安装 Node。
内存 ASGI/mock 测试验证请求、响应和 SSE 捕获，不访问真实网络。

手动演示时先停止 8135 上原有代理：终端 A 运行
`python examples/mock_backend.py`；终端 B 逐个运行：

```bat
python examples/quickstart.py
python examples/streaming_quickstart.py
python examples/tools_quickstart.py
```

mock 服务只是合成协议示例，不是完整模型后端。

## 9. 原理与边界

请求 body 原字节交给 HTTPX。SSE 使用 `aiter_raw()` 收到一块即转发，旁路解析器
处理跨块事件和 UTF-8；在流结束时落盘完整捕获。连接相关头会按新 HTTP 连接处理，
不承诺 TCP/HTTP 分块边界一致。记录按结束时间写入、按 sequence 恢复到达顺序。

Responses 用 `input`、`function_call`、`function_call_output`、`call_id` 和
`response.completed` 等事件；Chat Completions 用 `messages`、`choices`、
`delta`、`tool_calls` 和 `tool_call_id`。代理不把这两种格式互相转换。

普通 Responses SSE 和函数参数重组已测试。压缩 SSE 只透传与保存；核心记录器
没有通用 Chat Completions 最终快照重组（查看器另有部分展示解析）。长会话会占
内存；强制结束可能丢失未落盘的那次响应。WebSocket、不受限的内置工具重组、
真实网络增量延迟保证均不在当前验证范围。
