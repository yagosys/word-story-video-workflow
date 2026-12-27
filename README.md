# 单词词源短视频与哔哩哔哩投稿

仓库包含两个 Codex 技能。`$word-story-video` 研究词源并制作中文 MP4，`$bilibili-video-publish` 在浏览器中上传，使用原投稿页右侧的「小B帮你填」，按用户授权投稿并核对回执。

## Codex Cloud

在 Codex 的 **Work in → Cloud → Select environment → Create environment** 中选择本仓库。环境的 Install script 从仓库根目录执行以下命令。支持 Debian 和 Ubuntu 的 APT 环境。

```bash
bash install-cloud.sh
```

脚本检查 FFmpeg、Pillow、中文字体、音标字体和 eSpeak NG 普通话。在系统包不能直接安装且只缺 eSpeak NG 的托管镜像里，它用 APT 从配置好的软件源下载语音依赖，解包到仓库内的 `.cloud-runtime/`，渲染器会自动找到它。保留 Codex Cloud 提供的桌面和浏览器。任务使用 `/usr/bin/python3` 调用渲染器，以加载系统的 Pillow。环境配置完成后，从发布的环境启动一个新任务，确认依赖可用，再用下文的任务示例制作视频。

投稿需要当前任务能控制共享浏览器，并且该浏览器能打开 B 站。在任务的 **Desktop** 中接管 Chromium，手工登录 B 站后交还控制。成片和浏览器使用同一任务环境。若新任务需要重新登录，在新的共享桌面完成认证。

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

在同一台 VM 上使用能访问成片文件的浏览器。Codex Cloud 可使用其共享桌面。独立 VM 需要可交互桌面；X11 下可使用安装脚本提供的 `scrot`、`xdotool` 和 `xclip` 控制浏览器。首次在独立 VM 使用 Codex CLI 时运行 `codex login`，并在该 VM 的浏览器手工登录 B 站。制作时使用 Codex 的图像生成和联网能力。

在 Codex 里发出这个任务，成片和投稿结果会分别核验。

> 使用 $word-story-video 自动选一个英语单词，在当前目录生成并验证一条 MP4。再使用 $bilibili-video-publish 上传，在原投稿页右侧用小B完成必选项、知识分区和简介，核对后立即投稿，给我本地成片路径和投稿回执。

Debian 使用本机 eSpeak NG 语音。成片前试听中英文发音，并在浏览器投稿页上按实际制作方式核对 AI 创作声明。
