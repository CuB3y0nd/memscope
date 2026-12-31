<h1 align="center">MemScope</h1>
<h2 align="center">AI Agent 的长期记忆调试器</h2>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
</p>

<p align="center">
  <a href="#运行演示">运行演示</a> ·
  <a href="#四类记忆问题">四类记忆问题</a> ·
  <a href="#为什么选择-memscope">为什么选择 MemScope？</a>
</p>

把 MemScope 接到现有的 Agent 和记忆后端，就能查一条记忆是怎么来的、后来改过什么、在哪些会话里被送进了模型。

一次对话看着没问题，隔了几个会话，Agent 却因为一条记忆答错了。可能是一开始就记错了，也可能是旧信息没更新，或者是记对了却用错地方。如果 Agent 又把自己的回答存回记忆，错误还可能被带到更多对话里。

用 MemScope 可以：

- **提前发现问题。** 在记忆变化时做检查，尽早发现可能影响后续任务的错误。
- **跨会话追查原因。** 在 Workbench 里对照原始输入、记忆的各个版本，以及模型当时收到的内容。也可以让 AI Analyst 接着查，给出补丁建议。
- **先验证，再批准补丁。** 从同一个状态恢复两份隔离副本，只改其中一份，再把任务各跑一遍。看看问题有没有解决、原本正常的任务还能不能过，再决定是否把补丁用到已登记的测试实例上。

https://github.com/user-attachments/assets/f787a5e8-f14d-44aa-921f-dab379762719

## 四类记忆问题

打勾的是目前支持检测的问题。

- [x] **记忆完整性受损。** 摘要漏了关键限制，或把没依据的说法写成了事实。对照原文，看哪一步改了原意。
- [x] **记忆状态演变错误。** 用户已经更正，Agent 还是把旧信息当真。也可能是合并时弄丢了还适用的例外。对照版本，看问题出在哪次更新。
- [ ] **记忆使用错误。** 正确的记忆也可能没被搜到、没送给模型，或用错了地方。对照召回结果和模型输入，看看问题出在哪一步。
- [ ] **累积性行为漂移。** 每次更新单看都说得过去，日积月累，Agent 的做法却变了。它还可能把自己的回答写回记忆，让同一种错误反复出现。对照几个会话的行为，看看这些记忆是怎么累积起来的。

## 为什么选择 MemScope？

任务出了问题，让通用 Agent 直接查记忆库，它看到的是现在的记录，可能和出错时模型看到的那版不同。有些后端还会因为这次查询更新访问记录，影响下次召回。

- **主动发现问题。** 记忆一有变化就可以检查，在影响后续任务前提前发现风险。
- **非干扰式记忆观测。** MemScope 记录原本就会发生的记忆写入、更新和召回。调试时查 Journal，避免额外触发召回或改变线上记忆。
- **跨会话证据。** 从当时送进模型的那版记忆，一路查回它的来源。
- **可规模化检查。** 每次先看新变化和直接相关的证据，缺什么再补查。
- **隔离验证。** 让原版和补丁版从同一个状态出发，看看补丁有没有解决问题、有没有影响原本正常的行为。

## 运行演示

### 前端快速体验（Windows 和 Linux）

请自行安装 **Node.js 26.13.1** 和 **pnpm 12.23.0**，并确保终端能找到这两个命令。在 Windows 的 PowerShell、命令提示符或 Linux 的终端里进入仓库根目录，然后运行下面两行。

```sh
pnpm --dir web install --frozen-lockfile
pnpm --dir web demo
```

打开终端打印的地址，默认是 [REPLAY](http://127.0.0.1:5712/replay)。从 Kestrel、Maple、Cedar 中选一个，再打开 **Workbench** 同步查看任务记录、检查结果、Finding 和修复对照。点击 **Apply** 会播放录下来的修复过程，点击 **Retry question** 能看到那次运行里 Agent 重试后的实际回答。点击 **Choose another scenario** 会清空两个页面上的本轮记录。

REPLAY 默认以 1× 按录制时的节奏播放。可在 **Speed** 中切到 1.5×、2×、2.5×、3× 或 3.5×，Workbench 会同步跟进。

预览逐条回放 Benchmark Agent 的实际回答。无需登录或填写令牌，也无需 Docker、Rust、Python、本地模型或 Credits。Linux 上装好依赖后，也可以用 `./scripts/demo --frontend-only` 启动同一个预览。在终端按 Ctrl+C 停止预览。

### 完整本地演示（Linux）

打开 **REPLAY** 看对话怎么一步步展开，再到 MemScope 里查演示 Agent 记下了什么。演示 Agent 用 OpenAI Agents SDK 和 Mem0，模型通过 llama.cpp 在本地运行。

#### 准备环境

- 在 Linux 上准备 Docker Engine（含 Compose）、Rust、Node.js、pnpm 和 uv。[开发工具版本](CONTRIBUTING.md#contribute-to-memscope)
- 安装 llama.cpp 的 `llama-server`，把指定的三个 GGUF 模型文件放到 `~/.local/share/llama.cpp/models/`。[模型下载](examples/benchmark-agent/README.md#before-you-begin)
- 默认使用 Codex CLI，请先用 ChatGPT 账号登录。要用 Kimi Code CLI，请先运行 `kimi login`，再用 `--provider kimi` 启动。[演示准备说明](benchmarks/walkthrough/README.md#start)

#### 启动演示

在仓库根目录运行下面的命令。脚本会构建演示，并在终端列出 REPLAY 和 Workbench 的地址，以及临时访问令牌。

```sh
./scripts/demo                  # Codex CLI
./scripts/demo --provider kimi  # Kimi Code CLI
```

1. 打开 **Workbench**，用终端里的令牌登录。在 **Settings → Models and Budget** 里可以分别选择 Analyst 和 Reviewer 的模型与推理强度。
2. 在 **REPLAY** 选一段对话，点 **Start simulation**。这一步会用保存的模型配置在线复核选中的证据。Codex 模式的初始额度为 **5 估算 Credits**，Kimi 模式为 **24 次未定价调用**。已经发出的请求仍可能让总用量超出边界。
3. 在 **REPLAY** 看对话，在 Workbench 的 **Traces** 里查观测记录。如果出现 **Finding**，点进去看证据和补丁建议。对照实验通过后，可以点 **Apply**，把补丁应用到已经停止写入的测试实例。

在运行脚本的终端按 Ctrl+C 可以停止演示。[完整演示指南](benchmarks/walkthrough/README.md)
