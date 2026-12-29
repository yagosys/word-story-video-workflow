# 单词词源短视频与哔哩哔哩投稿

仓库包含两个 Codex 技能。`$word-story-video` 研究词源并制作中文 MP4，`$bilibili-video-publish` 在浏览器中上传，使用原投稿页右侧的「小B帮你填」，按用户授权投稿并核对回执。

## Codex Cloud

在 Codex 的 **Work in → Cloud → Select environment → Create environment** 中选择本仓库。环境的 Install script 从仓库根目录执行以下命令。支持 Debian 和 Ubuntu 的 APT 环境。

```bash
bash install-cloud.sh
```

脚本检查 FFmpeg、Pillow、中文字体、音标字体和 eSpeak NG 普通话，并安装桌面备用操作用的 `xdotool` 和 `xclip`。无法安装系统包时，脚本从已配置的 APT 软件源下载缺失的语音和桌面工具，解包到仓库内的 `.cloud-runtime/`。使用桌面备用操作前，在仓库目录运行 `export PATH="$PWD/.cloud-runtime/bin:$PATH"`。任务使用 `/usr/bin/python3` 调用渲染器，以加载系统的 Pillow。环境配置完成后，从发布的环境启动一个新任务，确认依赖可用，再用下文的任务示例制作视频。

投稿需要当前任务能控制共享浏览器，并且该浏览器能打开 B 站。在任务的 **Desktop** 中接管 Chromium，手工登录 B 站后交还控制。成片和浏览器使用同一任务环境。若新任务需要重新登录，在新的共享桌面完成认证。

### 可选的 B 站个人凭据

在私有 Cloud 环境的 **Environment variables** 中，将 `bilibili_username` 和 `bilibili_password` 配为 **Personal**。在 [Personal vault](https://chatgpt.com/settings/codex-cloud?tab=personal-vault) 中分别保存同名 **Environment variable**，将 **Applies to** 设为 **Selected environments** 并只选此环境。新任务可以读取所请求的个人变量。按 [Codex Cloud 文档](https://learn.chatgpt.com/docs/environments/cloud-environments#configure-environment-variables-and-network-secrets)，直接变量值对任务可读。

先检查 Chromium 是否已有登录。若需要重新登录，账号密码仅用于用户授权的 B 站官方登录页面。使用支持私密填充的工具，或交还桌面由用户输入。B 站要求扫码、短信或其他验证时保留页面并交接。凭据值应留在个人保管库或本机受保护的 `.env`，避免写入命令输出、聊天或仓库。

### 通过已授权的 SOCKS5 代理访问 B 站

在私有 Cloud 环境中设置托管 Tailscale。设备授权密钥启用 Reusable 和 Ephemeral，并使用 `tag:codex-cloud`。Tailnet 策略只给这个标签到代理服务器 Tailnet IPv4 的 `tcp:6007` 授权。保留服务器现有公网服务规则，并为 `tailscale0` 的 IPv4 和 IPv6 入站设置 UFW 拒绝规则。此方案由 UFW 管理服务器的防火墙，服务器 Tailscale 使用 `--netfilter-mode=off`，以普通节点加入 Tailnet。服务器的 SOCKS5 使用可热加载的 JSON 地址白名单。

在代理服务器上安装同步脚本。参数分别是服务器的 Tailnet IPv4 和当前 SOCKS5 白名单路径。迁移本工作流以前手工设置的单地址 UFW 和白名单规则时，可在最后传入那个已授权的 Cloud 节点 IPv4 来接管该规则。

```bash
sudo bash install-codex-tailnet.sh SERVER_TAILNET_IPV4 /absolute/path/to/socks-allowlist.json
```

定时器核对已登录且在线的 `tag:codex-cloud` 节点，为每个节点同步精确到地址的 `tailscale0` → `6007/tcp` 放行和 SOCKS5 白名单。节点离线后移除脚本管理的条目。可用 `systemctl status word-story-codex-access.timer` 和 `journalctl -u word-story-codex-access.service` 核对同步状态。

在私有 Cloud 环境的运行时变量中设置 `BILIBILI_SOCKS_TARGET=SERVER_TAILNET_IPV4:6007`，保存配置并启动新任务。把工作区 checkout 同步到所需的 GitHub 提交，打开 Desktop，再执行以下命令。启动器通过 Cloud 的托管 TCP 代理建立仅监听回环地址的 SOCKS5 转发，验证 B 站首页后打开专用 Chromium。`--check-only` 只验证网络并准备转发。默认浏览器状态目录为 `.bilibili-browser/`，同一任务重跑时复用。

```bash
python3 scripts/cloud-bilibili-browser.py
```

在专用 Chromium 完成 B 站登录，然后交还桌面控制。独立 Debian VM 或已能直接访问 B 站的环境，可继续使用其现有浏览器。

## Debian VM

把仓库克隆到 VM，在仓库目录中运行 `bash install-debian.sh`。脚本通过 Debian APT 安装 FFmpeg、Pillow、Noto CJK 字体、eSpeak NG 普通话和所需的基础工具。有 Chrome、Chromium 或 Codex Cloud 自带浏览器时会复用。已有 Codex 的 VM 直接使用；独立 VM 需要安装 Codex CLI 时，由普通账户运行 `bash install-debian.sh --with-codex`。系统包安装需要 root 或该账户已有的非交互 sudo 权限。只装渲染依赖时用 `--render-only`，需要从无桌面的独立 VM 安装 XFCE 时用 `--with-desktop`。

新 VM 的 cloud-init 配置可合并以下安装步骤。示例使用 Debian 官方云镜像的 `debian` 账户；若镜像使用其他用户名，替换用户名和主目录。已有桌面的镜像可省略 `--with-desktop`。

```yaml
#cloud-config
packages: [git, curl]
runcmd:
  - [runuser, -u, debian, --, git, clone, 'https://github.com/yagosys/word-story-video-workflow.git', /home/debian/word-story-video-workflow]
  - [bash, /home/debian/word-story-video-workflow/install-debian.sh, --with-desktop]
  - [runuser, -u, debian, --, bash, /home/debian/word-story-video-workflow/install-debian.sh, --with-codex]
```

在仓库目录启动 Codex，它会从 `.agents/skills/` 加载两个技能。需要为其他目录启用时可把两个完整的技能目录复制到 `~/.agents/skills/`。在 Debian 上如果默认 `python3` 未加载 APT 安装的 Pillow，可用 `/usr/bin/python3` 运行渲染器。

## 验证全流程

要验证新云电脑能否独立完成流程，从已发布的私有环境新开一个 Cloud 任务。让任务使用最新仓库代码；环境快照尚未包含新版依赖时，在新任务里先运行 `bash install-cloud.sh`。为这次验证新建成片目录和投稿账本。先检查 B 站代理和桌面是否可用，确认当前登录状态，再为一个尚未发布的单词从头制作。记录是否需要手工登录或站点验证，以及上传要用文件选择还是拖放。从词源脚本开始验证，直到创作中心出现对应稿件和实际发布状态。

在同一台 VM 上使用能访问成片文件的浏览器。Codex Cloud 可使用其共享桌面。独立 VM 需要可交互桌面；X11 下可使用安装脚本提供的 `scrot`、`xdotool` 和 `xclip` 控制浏览器。首次在独立 VM 使用 Codex CLI 时运行 `codex login`，并在该 VM 的浏览器手工登录 B 站。制作时使用 Codex 的图像生成和联网能力。

在 Codex 里发出这个任务，成片和投稿结果会分别核验。

> 使用 $word-story-video 自动选一个英语单词，在当前目录生成并验证一条 MP4。再使用 $bilibili-video-publish 上传，在原投稿页右侧用小B完成必选项、知识分区和简介，核对后立即投稿，给我本地成片路径和投稿回执。

本机 Apple Silicon Mac 在本地权重和 MPS 可用时，系列新视频优先用 `voxcpm2-v1`。从技能目录运行 `python3 scripts/render.py --preferred-speech-profile` 可检查本机所用配置。安装和覆盖路径见[本机 VoxCPM2 配音](.agents/skills/word-story-video/references/manifest.md#本机-voxcpm2-配音)。

Codex Cloud 使用 `tingting-v1`，复用 `preposterous` 的 macOS 婷婷女声和语速 200。Cloud 负责编写脚本、生成画面、渲染和投稿，Mac 用同一份脚本生成配音 ZIP，再传回 Cloud 合成。可从当前 Codex 工作区通过已授权的官方 SSH 或文件附件传输。缺少可用 Mac 时，先保留脚本和画面，等配音就绪再成片。命令见[婷婷配音](.agents/skills/word-story-video/references/manifest.md#婷婷配音)。投稿页按实际制作方式核对 AI 创作声明。

## 原著连载与续读

使用 `$word-story-video` 从指定原著选词时，为同一本书的每个版本保存一份阅读进度。自动取页使用含可复制文字的 PDF。用安装了 `pypdf` 的 Python 执行下列命令。若当前环境缺少这个包，可在自己的 Python 虚拟环境中运行 `python -m pip install pypdf`。

从仓库根目录运行，替换示例书名、版本和 PDF 路径。`--body-start` 填正文首页在 PDF 阅读器中的物理页序号，从 1 起算。

```bash
book_pages=.agents/skills/word-story-video/scripts/book-pages.py
python3 "$book_pages" novel-reading-progress.json init --book '书名' --edition '出版社和译者'
python3 "$book_pages" novel-reading-progress.json attach /absolute/path/to/book.pdf --body-start 9
python3 "$book_pages" novel-reading-progress.json next
```

`next` 给出正文相对页序、PDF 页序和以前选过的词。完成本页约定的工作后，用返回的正文页序和实际选词执行 `finish`，例如 `python3 "$book_pages" novel-reading-progress.json finish 1 --words lucid candid`。用户要求投稿时，收到约定稿件的 B 站回执后再推进。中断后重复执行 `next` 会取回同一页。需要跨环境续跑时，复用进度文件和同一份 PDF，并用原来的正文起始页重新绑定新路径。请将原著 PDF 放在仓库外。

## 批量投稿与续跑

先为本次授权的每一条成片确定可以查重的标题。每条独立保存 MP4、脚本和来源。把账本放在同一个输出目录，并在每条通过画面及音轨检查后登记成片。

```bash
python3 scripts/bilibili-batch.py /workspace/shared/word-story-batch/bilibili-batch.json init WORD1 WORD2
python3 scripts/bilibili-batch.py /workspace/shared/word-story-batch/bilibili-batch.json ready WORD1 --file /absolute/path/to/WORD1.mp4 --title '稿件实际标题'
```

逐条使用投稿技能，先在稿件管理查关键词和完整标题，有匹配条目时核对素材和状态。对仍待投稿的 `ready` 条目，上传并核对表单后，在点击「立即投稿」前执行 `bilibili-batch.py 帐本路径 begin WORD1`。这个操作会复核 MP4 的 SHA-256 并将条目标为 `pending`。在看到成功回执或确认稿件管理中的对应稿件后，用 `confirm` 登记；有 BV 时加 `--bv`，有准确状态时加 `--site-status`。

```bash
python3 scripts/bilibili-batch.py /workspace/shared/word-story-batch/bilibili-batch.json checkpoint WORD1 form --observation '上传已完成，小B仍未回填分区'
python3 scripts/bilibili-batch.py /workspace/shared/word-story-batch/bilibili-batch.json confirm WORD1 --evidence success-page
python3 scripts/bilibili-batch.py /workspace/shared/word-story-batch/bilibili-batch.json list
```

`checkpoint` 记录当前阶段、时间和观察到的结果，保留原投稿状态。续跑时复用同一账本、成片和浏览器配置。跳过 `submitted`，先复查 `pending`。有匹配稿件时用 `--evidence matching-management-entry` 补记。提交结果不明确时继续查稿件管理并保留 `pending`，同时处理其他已授权稿件。浏览器、上传和小B的可恢复错误按[投稿技能](.agents/skills/bilibili-video-publish/SKILL.md#投稿中断时续跑)处理。结束时给出每条的稿件状态和可见视频链接。
