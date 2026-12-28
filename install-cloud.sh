#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd -- "$(dirname -- "$0")" && pwd)
cd "$repo_dir"

if [[ "$EUID" == 0 ]] || sudo -n -l /usr/bin/apt-get update >/dev/null 2>&1; then
  exec bash install-debian.sh --render-only --with-x11-tools
fi

# Use the configured APT repositories to add missing tools to the checkout.
runtime_dir="$repo_dir/.cloud-runtime"
export PATH="$runtime_dir/bin:$PATH"
packages=()
if ! command -v espeak-ng >/dev/null; then
  packages+=(espeak-ng espeak-ng-data libespeak-ng1 libpcaudio0 libsonic0)
fi
if ! command -v xdotool >/dev/null; then
  packages+=(xdotool libxdo3)
fi
if ! command -v xclip >/dev/null; then
  packages+=(xclip)
fi

if ((${#packages[@]})); then
  download_dir=$(mktemp -d "$repo_dir/.cloud-packages.XXXXXX")
  trap 'rm -rf -- "$download_dir"' EXIT
  mkdir -p "$download_dir/lists" "$download_dir/packages" "$download_dir/runtime/bin"
  apt_options=(-o "Dir::State::lists=$download_dir/lists")
  apt-get "${apt_options[@]}" update --error-on=any
  (
    cd "$download_dir/packages"
    apt-get "${apt_options[@]}" download "${packages[@]}"
  )
  for package in "$download_dir"/packages/*.deb; do
    dpkg-deb -x "$package" "$download_dir/runtime"
  done

  if [[ -x "$download_dir/runtime/usr/bin/espeak-ng" ]]; then
    cat > "$download_dir/runtime/bin/espeak-ng" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
runtime=$(cd -- "$(dirname -- "$0")/.." && pwd)
library=$(find "$runtime/usr/lib" -name 'libespeak-ng.so.1' -print -quit)
data=$(find "$runtime/usr" -type d -name espeak-ng-data -print -quit)
if [[ -z "$library" || -z "$data" ]]; then
  echo 'The local eSpeak NG runtime is incomplete.' >&2
  exit 1
fi
export LD_LIBRARY_PATH="$(dirname -- "$library")${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export ESPEAK_DATA_PATH="$(dirname -- "$data")"
exec "$runtime/usr/bin/espeak-ng" "$@"
SH
    chmod +x "$download_dir/runtime/bin/espeak-ng"
    "$download_dir/runtime/bin/espeak-ng" -q -v cmn '安装自检。'
  fi
  if [[ -x "$download_dir/runtime/usr/bin/xdotool" ]]; then
    cat > "$download_dir/runtime/bin/xdotool" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
runtime=$(cd -- "$(dirname -- "$0")/.." && pwd)
library=$(find "$runtime/usr/lib" -name 'libxdo.so.3' -print -quit)
if [[ -z "$library" ]]; then
  echo 'The local xdotool runtime is incomplete.' >&2
  exit 1
fi
export LD_LIBRARY_PATH="$(dirname -- "$library")${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$runtime/usr/bin/xdotool" "$@"
SH
    chmod +x "$download_dir/runtime/bin/xdotool"
  fi
  if [[ -x "$download_dir/runtime/usr/bin/xclip" ]]; then
    ln -s ../usr/bin/xclip "$download_dir/runtime/bin/xclip"
  fi
  mkdir -p "$runtime_dir"
  cp -a "$download_dir/runtime/." "$runtime_dir/"
fi

/usr/bin/python3 - <<'PY'
from PIL import ImageFont

font = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 24, index=2)
assert 'CJK SC' in font.getname()[0], font.getname()
ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 24)
PY
ffmpeg -hide_banner -encoders | awk '$2 == "libx264" { h264 = 1 } $2 == "aac" { aac = 1 } END { exit !(h264 && aac) }'
ffprobe -version >/dev/null
espeak-ng -q -v cmn '安装自检。'
command -v xdotool >/dev/null
command -v xclip >/dev/null
echo 'Codex Cloud rendering and X11 desktop tools are ready.'
