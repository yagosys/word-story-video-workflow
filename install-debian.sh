#!/usr/bin/env bash
set -euo pipefail

install_browser=true
install_codex=false
install_desktop=false
install_x11_tools=false
for option in "$@"; do
  case "$option" in
    --render-only) install_browser=false ;;
    --with-codex) install_codex=true ;;
    --with-desktop) install_desktop=true ;;
    --with-x11-tools) install_x11_tools=true ;;
    -h|--help)
      echo 'Usage: ./install-debian.sh [--render-only | --with-desktop] [--with-codex] [--with-x11-tools]'
      exit 0 ;;
    *) echo "Unknown option: $option" >&2; exit 2 ;;
  esac
done

if [[ "$install_browser" == false && "$install_desktop" == true ]]; then
  echo '--render-only and --with-desktop cannot be used together.' >&2
  exit 2
fi

. /etc/os-release
if [[ "${ID:-}" != debian && ( "${ID:-}" != ubuntu || "$install_browser" == true || "$install_codex" == true ) ]]; then
  echo 'Use Debian for the full installer or Ubuntu with --render-only.' >&2
  exit 1
fi

if [[ "$install_codex" == true && "$EUID" == 0 ]]; then
  echo 'Run --with-codex as the regular account that will use Codex.' >&2
  exit 1
fi

packages=(ca-certificates espeak-ng ffmpeg fonts-dejavu-core fonts-noto-cjk git python3 python3-pil)
if [[ "$install_browser" == true ]] && ! command -v cloud-agent-browser-runtime >/dev/null; then
  install_x11_tools=true
  packages+=(scrot)
  if ! command -v chromium google-chrome google-chrome-stable >/dev/null; then
    packages+=(chromium)
  fi
fi
if [[ "$install_x11_tools" == true ]]; then
  packages+=(xclip xdotool)
fi
if [[ "$install_codex" == true ]]; then
  packages+=(curl)
fi
if [[ "$install_desktop" == true ]]; then
  packages+=(dbus-x11 lightdm lightdm-gtk-greeter xfce4 xorg xterm)
fi

missing=()
for package in "${packages[@]}"; do
  if [[ "$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null || true)" != installed ]]; then
    missing+=("$package")
  fi
done

if ((${#missing[@]})); then
  if [[ "$EUID" == 0 ]]; then
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends --no-remove "${missing[@]}"
  else
    sudo -n apt-get update
    sudo -n apt-get install -y --no-install-recommends --no-remove --download-only "${missing[@]}"
    sudo -n /usr/bin/env DEBIAN_FRONTEND=noninteractive /usr/bin/apt-get install -y --no-install-recommends --no-remove --no-download "${missing[@]}"
  fi
fi

if [[ "$install_codex" == true ]] && ! command -v codex >/dev/null && [[ ! -x "$HOME/.local/bin/codex" ]]; then
  installer=$(mktemp)
  trap 'rm -f "$installer"' EXIT
  curl -fsSL https://chatgpt.com/codex/install.sh -o "$installer"
  CODEX_NON_INTERACTIVE=1 sh "$installer"
fi

/usr/bin/python3 - <<'PY'
from PIL import ImageFont

font = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 24, index=2)
assert 'CJK SC' in font.getname()[0], font.getname()
ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 24)
PY
ffmpeg -hide_banner -encoders | awk '$2 == "libx264" { found = 1 } END { exit !found }'
ffprobe -version >/dev/null
espeak-ng -q -v cmn '安装完成。'
if [[ "$install_x11_tools" == true ]]; then
  command -v xdotool >/dev/null
  command -v xclip >/dev/null
fi
echo 'Video rendering dependencies are ready.'
