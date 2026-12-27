#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd -- "$(dirname -- "$0")" && pwd)
cd "$repo_dir"

if [[ "$EUID" == 0 ]] || command -v sudo >/dev/null; then
  exec bash install-debian.sh --render-only
fi

# The managed browser image already includes the render stack. Use the
# configured APT repositories to add missing speech tools to the checkout.
runtime_dir="$repo_dir/.cloud-runtime"
if ! command -v espeak-ng >/dev/null && [[ ! -x "$runtime_dir/bin/espeak-ng" ]]; then
  download_dir=$(mktemp -d "$repo_dir/.cloud-speech.XXXXXX")
  trap 'rm -rf -- "$download_dir"' EXIT
  mkdir -p "$download_dir/lists" "$download_dir/packages" "$download_dir/runtime/bin"
  apt_options=(-o "Dir::State::lists=$download_dir/lists")
  apt-get "${apt_options[@]}" update --error-on=any
  (
    cd "$download_dir/packages"
    apt-get "${apt_options[@]}" download espeak-ng espeak-ng-data libespeak-ng1 libpcaudio0 libsonic0
  )
  for package in "$download_dir"/packages/*.deb; do
    dpkg-deb -x "$package" "$download_dir/runtime"
  done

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
  mv -T -- "$download_dir/runtime" "$runtime_dir"
fi

export PATH="$runtime_dir/bin:$PATH"
/usr/bin/python3 - <<'PY'
from PIL import ImageFont

font = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 24, index=2)
assert 'CJK SC' in font.getname()[0], font.getname()
ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 24)
PY
ffmpeg -hide_banner -encoders | awk '$2 == "libx264" { h264 = 1 } $2 == "aac" { aac = 1 } END { exit !(h264 && aac) }'
ffprobe -version >/dev/null
espeak-ng -q -v cmn '安装自检。'
echo 'Codex Cloud rendering dependencies are ready.'
