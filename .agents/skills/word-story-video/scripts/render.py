#!/usr/bin/env python3
"""Render a sourced word-story manifest into a vertical narrated MP4."""
import argparse
import hashlib
import html
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import urlparse

W, H = 720, 1280
TINGTING_SPEECH = {'profile': 'tingting-v1', 'engine': 'say', 'voice': 'Tingting', 'rate': 200}
VOXCPM_PROFILE = 'voxcpm2-v1'
SERIES_SPEECH = {
    'profile': 'word-story-v1',
    'engine': 'eSpeak NG',
    'version': '1.52.0',
    'voice': 'cmn',
    'english_voice': 'en-us',
    'rate': 205,
}
SERIES_PRONUNCIATIONS = {
    'quarantine': "kw'O:r@nt,i:n",
    'quarantined': "kw'O:r@nt,i:nd",
    'nostalgia': "nO:st'aldZ@",
    'resilient': "rIz'Ilj@nt",
    'companion': "k@mp'anj@n",
    'circumspect': "s'3k@mspEkt",
    'rehearse': "r@h'3s",
    'rehearsing': "r@h'3sIN",
}
PRONUNCIATION_WORD = re.compile(r'\b(?:' + '|'.join(SERIES_PRONUNCIATIONS) + r')\b', re.IGNORECASE | re.ASCII)
ENGLISH_RUN = r"[A-Za-z]+(?:[’'\-][A-Za-z]+)*(?:[ \t]+[A-Za-z]+(?:[’'\-][A-Za-z]+)*)*"
LOCAL_ESPEAK = (Path(__file__).resolve().parent / '../../../../.cloud-runtime/bin/espeak-ng').resolve()
if sys.platform == 'darwin':
    SPEECH_ENGINE = 'say'
    FONT = Path('/System/Library/Fonts/STHeiti Medium.ttc')
    FONT_INDEX = 0
    IPA_FONT = Path('/System/Library/Fonts/Supplemental/Arial.ttf')
else:
    SPEECH_ENGINE = 'espeak-ng'
    if not shutil.which(SPEECH_ENGINE) and LOCAL_ESPEAK.is_file():
        SPEECH_ENGINE = str(LOCAL_ESPEAK)
    FONT = Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
    FONT_INDEX = 2  # Simplified Chinese face in Debian's Noto Sans CJK collection.
    IPA_FONT = Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')


def run(args):
    subprocess.run(args, check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)


def voxcpm_command():
    if sys.platform != 'darwin' or platform.machine() != 'arm64':
        return None
    local = Path.home() / '.local/share/word-story-video'
    python = Path(os.environ.get('WORD_STORY_VOXCPM_PYTHON', local / 'voxcpm-venv/bin/python')).expanduser()
    model = Path(os.environ.get('WORD_STORY_VOXCPM_MODEL', local / 'VoxCPM2')).expanduser()
    model_files = ('config.json', 'tokenizer.json', 'tokenizer_config.json', 'model.safetensors', 'audiovae.pth')
    if not python.is_file() or not os.access(python, os.X_OK):
        return None
    if not all((model / name).is_file() for name in model_files):
        return None
    helper = Path(__file__).with_name('voxcpm_narration.py').absolute()
    return [str(python.absolute()), str(helper), str(model.absolute())]


def preferred_speech_profile():
    command = voxcpm_command()
    if command:
        try:
            result = subprocess.run([*command, '--check'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            return TINGTING_SPEECH['profile']
        if result.returncode == 0:
            return VOXCPM_PROFILE
    return TINGTING_SPEECH['profile']


def generate_voxcpm(command, scenes, directory):
    request = directory / 'voxcpm-request.json'
    receipt = directory / 'voxcpm-receipt.json'
    request.write_text(json.dumps([scene['narration'] for scene in scenes], ensure_ascii=False), encoding='utf-8')
    run([*command, str(request), str(receipt)])
    files = [directory / f'voxcpm-{number + 1:02d}.wav' for number in range(len(scenes))]
    return files, json.loads(receipt.read_text(encoding='utf-8'))


def resolve_speech(data):
    profile = data.get('speech_profile')
    if profile == TINGTING_SPEECH['profile']:
        check_tingting_settings(data)
        if sys.platform != 'darwin' or not shutil.which('/usr/bin/say'):
            raise ValueError('tingting-v1 requires macOS Tingting. Prepare a narration ZIP on a Mac and pass --narration-bundle.')
        return '/usr/bin/say', {**TINGTING_SPEECH, 'macos_version': platform.mac_ver()[0]}
    if profile is None:
        engine = 'say' if SPEECH_ENGINE == 'say' else 'eSpeak NG'
        voice = data.get('voice', 'Tingting') if engine == 'say' else data.get('linux_voice', 'cmn')
        if not shutil.which(SPEECH_ENGINE):
            raise ValueError(f'Missing executable: {SPEECH_ENGINE}')
        return SPEECH_ENGINE, {'engine': engine, 'voice': voice, 'rate': int(data.get('speech_rate', 185))}

    if profile != SERIES_SPEECH['profile']:
        raise ValueError(f'Unknown speech profile: {profile}')
    if 'voice' in data or 'linux_voice' in data or int(data.get('speech_rate', SERIES_SPEECH['rate'])) != SERIES_SPEECH['rate']:
        raise ValueError(f'{profile} fixes the voice and speech rate; remove manifest voice and rate overrides')

    version = SERIES_SPEECH['version']
    candidates = dict.fromkeys(filter(None, (
        shutil.which(str(LOCAL_ESPEAK)),
        shutil.which(str(Path.home() / '.local/bin/espeak-ng')),
        shutil.which('espeak-ng'),
    )))
    for engine in candidates:
        if '.work' in Path(engine).resolve().parts:
            continue
        result = subprocess.run([engine, '--version'], capture_output=True, text=True)
        if result.returncode == 0 and re.search(rf'eSpeak NG\s+text-to-speech:\s+{re.escape(version)}(?=\s|$)', result.stdout):
            return engine, SERIES_SPEECH.copy()
    raise ValueError(f'{profile} requires eSpeak NG {version}; install the approved engine before rendering')


def check_tingting_settings(data):
    if data.get('speech_profile') != TINGTING_SPEECH['profile']:
        raise ValueError('Narration bundles require speech_profile tingting-v1')
    if (data.get('voice', TINGTING_SPEECH['voice']) != TINGTING_SPEECH['voice']
            or data.get('speech_rate', TINGTING_SPEECH['rate']) != TINGTING_SPEECH['rate']
            or 'linux_voice' in data or data.get('speech_languages')):
        raise ValueError('tingting-v1 fixes the same Apple Tingting voice and rate 200 for the entire narration')


def scene_receipt(scene, audio):
    return {
        'text_sha256': hashlib.sha256(scene['narration'].encode('utf-8')).hexdigest(),
        'audio_sha256': hashlib.sha256(audio).hexdigest(),
    }


def narration_name(number):
    return f'{number + 1:02d}.aiff'


def prepare_narration(data, word, target):
    check_tingting_settings(data)
    if target.suffix.lower() != '.zip' or target.exists():
        raise ValueError('Provide a new .zip path for the narration bundle')
    engine, speech = resolve_speech(data)
    with tempfile.TemporaryDirectory(prefix='word-voice-') as temporary:
        files = []
        receipts = []
        for i, scene in enumerate(data['scenes']):
            path = Path(temporary) / narration_name(i)
            synthesize(engine, speech, scene['narration'], path, {})
            files.append(path)
            receipts.append(scene_receipt(scene, path.read_bytes()))
        with zipfile.ZipFile(target, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                archive.write(path, path.name)
            archive.writestr('narration.json', json.dumps({'word': word, 'speech': speech, 'scenes': receipts}))


def read_narration(data, word, bundle, temp):
    check_tingting_settings(data)
    names = [narration_name(i) for i in range(len(data['scenes']))]
    with zipfile.ZipFile(bundle) as archive:
        if sorted(archive.namelist()) != sorted([*names, 'narration.json']):
            raise ValueError('The narration bundle must contain exactly one audio file per scene and its receipt')
        receipt = json.loads(archive.read('narration.json'))
        if not isinstance(receipt, dict) or receipt.get('word') != word:
            raise ValueError('The narration bundle belongs to a different episode')
        speech = receipt.get('speech')
        if (not isinstance(speech, dict)
                or any(speech.get(key) != value for key, value in TINGTING_SPEECH.items())
                or not isinstance(speech.get('macos_version'), str) or not speech['macos_version']):
            raise ValueError('The narration bundle does not record the approved macOS Tingting settings')
        records = receipt.get('scenes')
        if not isinstance(records, list) or len(records) != len(names):
            raise ValueError('The narration receipt does not cover every scene')
        files = []
        for i, name in enumerate(names):
            payload = archive.read(name)
            if records[i] != scene_receipt(data['scenes'][i], payload):
                raise ValueError(f'Scene {i + 1}: narration text or audio changed; regenerate the bundle on the Mac')
            path = temp / name
            path.write_bytes(payload)
            files.append(path)
    return files, speech


def tagged_narration(text, languages):
    def voice_tag(locale, phrase):
        if locale == SERIES_SPEECH['english_voice']:
            phrase = PRONUNCIATION_WORD.sub(
                lambda word: ' [[' + SERIES_PRONUNCIATIONS[word[0].lower()] + ']] ', phrase
            )
        return f' <voice name="{locale}"> {html.escape(phrase, quote=False)} </voice> '

    def tag_english(section):
        parts = []
        start = 0
        for match in re.finditer(ENGLISH_RUN, section, re.ASCII):
            parts.append(html.escape(section[start:match.start()]))
            parts.append(voice_tag(SERIES_SPEECH['english_voice'], match[0]))
            start = match.end()
        parts.append(html.escape(section[start:]))
        return ''.join(parts)

    overrides = {phrase.casefold(): locale for phrase, locale in languages.items()}
    if not overrides:
        return tag_english(text)
    foreign = [rf'(?<![A-Za-z]){re.escape(phrase)}(?![A-Za-z])' for phrase in sorted(overrides, key=len, reverse=True)]
    matcher = re.compile('|'.join(foreign), re.IGNORECASE)
    result = []
    start = 0
    for match in matcher.finditer(text):
        result.append(tag_english(text[start:match.start()]))
        phrase = match[0]
        result.append(voice_tag(overrides[phrase.casefold()], phrase))
        start = match.end()
    result.append(tag_english(text[start:]))
    return ''.join(result)


def synthesize(engine, speech, text, path, languages):
    voice = speech['voice']
    rate = str(speech['rate'])
    if speech['engine'] == 'say':
        run([engine, '-v', voice, '-r', rate, '-o', str(path), text])
        return

    args = [engine, '-v', voice, '-s', rate, '-w', str(path)]
    if speech.get('profile') == SERIES_SPEECH['profile']:
        args.append('-m')
        text = tagged_narration(text, languages)
    run([*args, '--', text])


def fit_lines(draw, text, font, max_width):
    lines = []
    for paragraph in text.split('\n'):
        line = ''
        for ch in paragraph:
            candidate = line + ch
            if line and draw.textlength(candidate, font=font) > max_width:
                lines.append(line.rstrip())
                line = ch.lstrip()
            else:
                line = candidate
        lines.append(line.rstrip())
    return lines


def validate_narration(data):
    word = data.get('word', '')
    if not re.fullmatch(r'[A-Za-z]+(?:-[A-Za-z]+)*', word):
        raise ValueError('word must contain only English letters and hyphens')
    scenes = data.get('scenes')
    if not isinstance(scenes, list) or not 6 <= len(scenes) <= 8:
        raise ValueError('provide 6–8 scenes')
    for n, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict) or not isinstance(scene.get('narration'), str) or not scene['narration'].strip():
            raise ValueError(f'scene {n} missing narration')
    return word.lower()


def validate(data):
    word = validate_narration(data)
    for key in ('title', 'phonetic'):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f'missing {key}')
    sources = data.get('sources')
    if not isinstance(sources, list) or len(sources) < 2:
        raise ValueError('at least two sources are required')
    for s in sources:
        if not all(isinstance(s.get(k), str) and s[k].strip() for k in ('label', 'url', 'supports')):
            raise ValueError('each source needs label, url and supports')
        parsed = urlparse(s['url'])
        if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.hostname in ('example.org', 'example.com'):
            raise ValueError('each source needs a real http(s) URL, not a placeholder')
    scenes = data['scenes']
    for n, s in enumerate(scenes, 1):
        for key in ('heading', 'hero', 'subtitle', 'image', 'credit'):
            if not isinstance(s.get(key), str) or not s[key].strip():
                raise ValueError(f'scene {n} missing {key}')
        img = Path(s['image'])
        if not img.is_absolute() or not img.is_file():
            raise ValueError(f'scene {n}: image must be an existing absolute path')
        pause = s.get('pause_after', 0.25)
        if type(pause) not in (int, float) or not 0 <= pause <= 10:
            raise ValueError(f'scene {n}: pause_after must be 0–10 seconds')
    if len({str(Path(s['image']).resolve()) for s in scenes}) < 3:
        raise ValueError('use at least three different scene images')
    if not 120 <= int(data.get('speech_rate', 185)) <= 240:
        raise ValueError('speech_rate must be 120–240')
    languages = data.get('speech_languages', {})
    if not isinstance(languages, dict) or any(
        not phrase.strip() or not isinstance(locale, str) or not re.fullmatch(r'[a-z]{2,3}(?:-[a-z0-9]+)*', locale)
        for phrase, locale in languages.items()
    ):
        raise ValueError('speech_languages must map spoken phrases to eSpeak NG language tags')
    if not 15 <= int(data.get('fps', 24)) <= 30:
        raise ValueError('fps must be 15–30')
    return word


def make_overlay(scene, number, path):
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    def font(size):
        return ImageFont.truetype(str(FONT), size, index=FONT_INDEX)

    draw.rounded_rectangle((26, 38, 694, 177), 20, fill=(5, 16, 27, 215))
    draw.text((48, 61), f'WORD STORY  /  {number:02d}', font=font(23), fill=(118, 231, 207))
    heading = fit_lines(draw, scene['heading'], font(34), 620)
    if len(heading) > 1:
        raise ValueError(f'scene {number}: heading too long')
    draw.text((48, 115), heading[0], font=font(34), fill='white')
    draw.rounded_rectangle((26, 865, 694, 1215), 22, fill=(5, 15, 25, 224))
    heroes = fit_lines(draw, scene['hero'], font(43), 615)
    subtitle = scene['subtitle']
    # Keep standalone IPA in a Latin font with a complete phonetic alphabet.
    subtitle_font = font(31)
    if re.fullmatch(r'/[ -~\u00a0-\u036f]+/', subtitle):
        subtitle_font = ImageFont.truetype(str(IPA_FONT), 31)
    subtitles = fit_lines(draw, subtitle, subtitle_font, 615)
    if len(heroes) > 2 or len(subtitles) > 4:
        raise ValueError(f'scene {number}: hero/subtitle too long for screen')
    y = 885
    for line in heroes:
        draw.text((50, y), line, font=font(43), fill=(255, 215, 135))
        y += 54
    y += 12
    for line in subtitles:
        draw.text((50, y), line, font=subtitle_font, fill=(241, 246, 244))
        y += 43
    if y > 1155:
        raise ValueError(f'scene {number}: text overlaps credit')
    credit = fit_lines(draw, scene['credit'], font(20), 615)
    if len(credit) > 1:
        raise ValueError(f'scene {number}: credit too long')
    draw.text((50, 1173), credit[0], font=font(20), fill=(160, 213, 204))
    img.save(path)


def background(src, dest):
    from PIL import Image, ImageOps

    with Image.open(src) as im:
        fitted = ImageOps.fit(im.convert('RGB'), (800, 1422), method=Image.Resampling.LANCZOS)
        fitted.save(dest, quality=94)


def duration(path):
    out = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', str(path)], text=True)
    return float(out.strip())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest', type=Path)
    p.add_argument('--output-dir', type=Path, default=Path.cwd())
    modes = p.add_mutually_exclusive_group()
    modes.add_argument('--check-only', action='store_true')
    modes.add_argument('--preview-narration', type=Path, help='Synthesize the first scene for an audio check')
    modes.add_argument('--prepare-narration', type=Path, help='Create a Tingting narration ZIP on macOS')
    modes.add_argument('--preferred-speech-profile', action='store_true', help='Print the available local speech profile')
    p.add_argument('--narration-bundle', type=Path, help='Use an existing Tingting narration ZIP')
    args = p.parse_args()
    if args.preferred_speech_profile:
        if args.manifest or args.narration_bundle:
            p.error('--preferred-speech-profile does not take a manifest or narration bundle')
        print(preferred_speech_profile())
        return
    if not args.manifest:
        p.error('--manifest is required for rendering or preparing narration')
    data = json.loads(args.manifest.read_text(encoding='utf-8'))
    if args.prepare_narration:
        if args.narration_bundle:
            p.error('--prepare-narration cannot be combined with --narration-bundle')
        prepare_narration(data, validate_narration(data), args.prepare_narration)
        print(args.prepare_narration)
        return

    with tempfile.TemporaryDirectory(prefix='word-video-') as tmp:
        render(data, args, Path(tmp))


def render(data, args, temp):
    word = validate_narration(data) if args.preview_narration else validate(data)
    audio_files = None
    vox = None
    if data.get('speech_profile') == VOXCPM_PROFILE:
        if args.narration_bundle or any(key in data for key in ('voice', 'linux_voice', 'speech_rate', 'speech_languages')):
            raise ValueError('voxcpm2-v1 uses its own fixed voice settings and cannot use a Tingting bundle')
        vox = voxcpm_command()
        if not vox:
            raise ValueError('voxcpm2-v1 needs a local Apple Silicon Mac with the VoxCPM environment and weights')
    elif args.narration_bundle:
        try:
            audio_files, speech = read_narration(data, word, args.narration_bundle, temp)
        except (OSError, zipfile.BadZipFile) as error:
            raise ValueError(f'Cannot read the narration bundle: {error}') from error
    else:
        engine, speech = resolve_speech(data)
    languages = data.get('speech_languages', {})
    suffix = '.aiff' if not vox and speech['engine'] == 'say' else '.wav'
    if args.preview_narration:
        preview = args.preview_narration
        if preview.suffix.lower() != suffix or preview.exists():
            raise ValueError(f'Provide a new {suffix} path for the narration preview')
        if vox:
            audio_files, _ = generate_voxcpm(vox, data['scenes'][:1], temp)
        if audio_files:
            shutil.copyfile(audio_files[0], preview)
        else:
            synthesize(engine, speech, data['scenes'][0]['narration'], preview, languages)
        print(preview)
        return

    for executable in ('ffmpeg', 'ffprobe'):
        if not shutil.which(executable):
            raise SystemExit(f'Missing executable: {executable}')
    if not FONT.is_file():
        raise SystemExit(f'Missing Chinese font: {FONT}')
    args.output_dir.mkdir(parents=True, exist_ok=True)
    target = args.output_dir / (word + '.mp4')
    sources_file = args.output_dir / (word + '-sources.md')
    script_file = args.output_dir / (word + '-script.json')
    if any(x.exists() for x in (target, sources_file, script_file)):
        raise SystemExit(f'Output already exists for {word}; choose another output directory or move the existing files.')
    scenes = data['scenes']
    for i, scene in enumerate(scenes):
        make_overlay(scene, i + 1, temp / f'{i}-overlay.png')
        background(scene['image'], temp / f'{i}-bg.jpg')
    if args.check_only:
        if vox:
            run([*vox, '--check'])
        print(f'Validated {word}: {len(scenes)} scenes, {len(data["sources"])} sources')
        return
    if vox:
        audio_files, speech = generate_voxcpm(vox, scenes, temp)
    clips = []
    for i, scene in enumerate(scenes):
        if audio_files:
            narration = audio_files[i]
        else:
            narration = temp / f'{i}{suffix}'
            synthesize(engine, speech, scene['narration'], narration, languages)
        clip = temp / f'{i}.mov'
        seconds = duration(narration) + scene.get('pause_after', 0.25)
        fps = str(data.get('fps', 24))
        graph = "[0:v]crop=720:1280:x='40+20*sin(t/4)':y='70+30*sin(t/5)'[bg];[bg][1:v]overlay=x=0:y='if(lt(t,0.5),40*(1-t/0.5),0)':shortest=1,format=yuv420p[v]"
        run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-loop', '1', '-framerate', fps, '-i', str(temp / f'{i}-bg.jpg'), '-loop', '1', '-framerate', fps, '-i', str(temp / f'{i}-overlay.png'), '-i', str(narration), '-filter_complex', graph, '-map', '[v]', '-map', '2:a', '-af', 'apad', '-t', f'{seconds:.3f}', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-c:a', 'pcm_s16le', str(clip)])
        clips.append(clip)
    # The concat list uses controlled filenames instead of user-provided paths.
    listing = temp / 'concat.txt'
    listing.write_text(''.join(f"file '{x.name}'\n" for x in clips), encoding='utf-8')
    built = temp / 'video.mp4'
    # Encode AAC once so each scene transition avoids separate encoder priming.
    run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'concat', '-safe', '1', '-i', str(listing), '-c:v', 'copy', '-c:a', 'aac', '-af', 'aresample=async=1:first_pts=0', '-movflags', '+faststart', str(built)])
    secs = duration(built)
    if not 40 <= secs <= 90:
        raise SystemExit(f'Rendered duration {secs:.1f}s is outside 40–90s; revise narration and try again.')
    shutil.copyfile(built, target)
    lines = [f'# {data["title"]}', '', f'单词：{data["word"]} {data["phonetic"]}', '', '## 来源', '']
    for s in data['sources']:
        lines.append(f'- [{s["label"]}]({s["url"]})：{s["supports"]}')
    lines += ['', '## 画面说明', '', '场景画面及标注：']
    lines += [f'- 第 {i} 场：{s["credit"]}' for i, s in enumerate(data['scenes'], 1)]
    sources_file.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    script_file.write_text(json.dumps({**data, 'rendered_speech': speech}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'{target}\n{sources_file}\n{script_file}\nDuration: {secs:.1f}s')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        raise SystemExit(f'Error: {e}')
    except ImportError as e:
        if e.name != 'PIL':
            raise
        raise SystemExit('Missing dependency: Pillow. Install it in the Python environment first.')
