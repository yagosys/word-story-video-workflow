# 渲染输入格式

每期生成一个 UTF-8 JSON 文件，含 6–8 场，合计约一分钟。至少用三张不同的 9:16 原创图片。配音用自然中文，英文原句可短引。用短字幕突出词形、含义转变和回忆提示，多行用 `\n`。音标单独作为一场的 `subtitle`，用 `/` 包住，渲染器会选择支持音标的字体。

`memory` 用来在写稿时核对教学逻辑，渲染器会原样保存在配音脚本中。`word_form` 记录如何从词源想起拼写或发音，`meaning_bridge` 记录从来源义到现代义的关系，`retrieval_cue` 记录隐藏答案时观众看到或听到的提示。三项都要落实到场景的实际字幕和配音。回忆题与答案分别用相邻两场，核对题面、配音和图片中出现的文字。在题面设置 `"pause_after": 2.7` 可在旁白播完后保留画面和静音约 2.7 秒。该字段接受 0–10 秒，默认 0.25 秒。

```json
{
  "word": "shelve",
  "phonetic": "/ʃelv/",
  "title": "为什么 shelve 是搁置？",
  "speech_profile": "tingting-v1",
  "memory": {
    "word_form": "shelf 是架子。记拼写时，把 shelf 词尾的 f 换成 ve，拼成 shelve。",
    "meaning_bridge": "把东西放到架子上 → 暂时收起来不用 → 把计划暂缓处理。",
    "retrieval_cue": "把一个提案暂时搁置，用哪个和架子有关的英文动词？"
  },
  "sources": [
    {"label": "Oxford: definition", "url": "https://example.org/definition", "supports": "词义与发音"},
    {"label": "Original example", "url": "https://example.org/example", "supports": "真实例句"}
  ],
  "scenes": [
    {"heading": "一部电影突然叫停", "hero": "SHELVED", "subtitle": "放到架子上 → 搁置", "narration": "完整的中文配音。", "image": "/absolute/path/scene1.png", "credit": "原创示意"}
  ]
}
```

以上仅示意格式，链接是占位符，不可用于实际成片。字数长时拆场次；单场字幕显示最多 4 行，超过会验证失败。所有资料都要真实核验。`word` 用英文单词和连字符；图片为已生成或用户授权的本地图片。`fps` 接受 15–30，默认 24。

## 婷婷配音

`tingting-v1` 复现用户认可的 `preposterous`。使用 macOS 的 `say -v Tingting -r 200`，每场直接读整段中英混合旁白。用自然短句和标点控制断句，音标放在字幕。回忆停顿用 `pause_after` 控制。渲染器把实际声音、语速和产出音轨所用的 macOS 版本写入 `rendered_speech`。如有 `voice` 或 `speech_rate`，值必须是 `Tingting` 和 `200`。

在装有婷婷声音的 Mac 上，可以直接预览和渲染。Cloud 或 Debian 先把同一份 JSON 交到 Mac 准备配音，再把 ZIP 传回渲染环境。Mac 准备配音时只读每场旁白，无需传图片。若修改旁白，重新生成 ZIP。Cloud 渲染时使用的原 JSON 仍指向该环境内的图片。

```bash
# macOS
python3 scripts/render.py --manifest episode.json --prepare-narration episode-tingting.zip

# Codex Cloud，从技能目录运行
/usr/bin/python3 scripts/render.py --manifest episode.json --narration-bundle episode-tingting.zip --preview-narration /tmp/episode-preview.aiff
/usr/bin/python3 scripts/render.py --manifest episode.json --narration-bundle episode-tingting.zip --output-dir output
```

`word-story-v1` 保留给已使用 eSpeak NG 的旧脚本。没有 `speech_profile` 的旧脚本继续使用原系统设置。

## 本机 VoxCPM2 配音

在本机 Apple Silicon Mac 上，从技能目录运行 `python3 scripts/render.py --preferred-speech-profile`。有可用的 VoxCPM2 本地权重、Python 环境和 MPS 时，输出 `voxcpm2-v1`，否则输出 `tingting-v1`。新一期把选到的值写入 `speech_profile`。Codex Cloud 和 Linux 直接按上文使用 `tingting-v1`。已有脚本按原来的 `speech_profile` 渲染。

本机默认查找 `~/.local/share/word-story-video/VoxCPM2` 的模型文件和 `~/.local/share/word-story-video/voxcpm-venv/bin/python`。已有模型与环境时，可分别设置 `WORD_STORY_VOXCPM_MODEL` 和 `WORD_STORY_VOXCPM_PYTHON` 指向现有目录和解释器，或在默认位置放符号链接。已验证的组合是 Python 3.12、`voxcpm==2.0.3` 和 `torch==2.11.0`。用独立环境安装这两个包并准备 [OpenBMB VoxCPM2 权重](https://huggingface.co/openbmb/VoxCPM2)。配音过程只读本地权重。

```bash
python3 scripts/render.py --manifest episode.json --preview-narration /tmp/episode-preview.wav
python3 scripts/render.py --manifest episode.json --output-dir output
```

模型为整期设计一个清晰的普通话女声，并用首场合成音频作为后续场次的音色参考。`rendered_speech` 记录模型、实际设备、版本和采样率。逐期核对英文目标词、例句和答案的读音。`voxcpm2-v1` 使用固定配音设置，婷婷配音 ZIP 仍使用 `tingting-v1`。

## 词形拆解示例

以 `serendipity` 为例，先找真实构成和熟悉的参照，再决定是否补充拼写助记。

- **词源。** `serendipity` 来自 `Serendip + -ity`。`Serendip` 和 `Serendib` 都是斯里兰卡的旧称。一条有文献支持的追溯经过 `Sarandīb`，上溯到 `Siṃhala + dvīpa`（僧伽罗人 + 岛）。用 `-dip/-dib` 对应古语 `dīpa/dvīpa` 的「岛」，把拼写接回童话里的出发地。[词源词典](https://www.etymonline.com/word/serendipity) · [梵语地名释义](https://www.iris.unict.it/retrieve/68852d58-46d9-41e9-88c5-9429433fcc9f/aam-Benadusi%202022.pdf#page=3) · [英语构词](https://accademiadellacrusca.it/it/consulenza/alla-felice-e-inaspettata-scoperta-della-serendipit%C3%A0/46966)
- **同源参照。** 学习者熟悉 `Maldives`（马尔代夫）时，可把它的 `-dives` 和 `Serendip` 的 `-dip` 放在同一张印度洋地图上。两个名称的后半段都可以联系表示「岛」的 `dvīpa/dīpa`。留一条岛名线索即可。[Sonja Fritz《迪维希语历史语法》](https://maritimeasiaheritage.cseas.kyoto-u.ac.jp/wp-content/uploads/2022/03/Fritz-Sonja.-2002.-The-Dhivehi-Language.-A-Descriptive-and-Historical-Grammar-of-Maldivian-and-Its-Dialects-vol1.pdf#page=21)
- **拼写助记。** 记不住 `Serendip` 的开头时，用 `serene` 去掉末尾的 `e`，接 `dip`，再加 `-ity`。可以想象在宁静的海湾把手伸进水里，意外摸到旧硬币。把场景标作助记，让硬币对应「意外收获」。最后跟读整词 `/ˌserənˈdɪpəti/`，重音在 `DIP`。[牛津高阶词典](https://www.oxfordlearnersdictionaries.com/definition/english/serendipity)
