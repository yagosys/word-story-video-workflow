#!/usr/bin/env python3
"""Generate one episode with local VoxCPM2, loading the model once."""

import argparse
from importlib.metadata import version
import json
import os
from pathlib import Path


VOICE = '成年女性，普通话清晰自然，语速中等，像英语老师讲短故事，英文单词和例句用自然的美式发音'
SEED = 42


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('request', nargs='?', type=Path)
    parser.add_argument('receipt', nargs='?', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if not args.check and (not args.request or not args.receipt):
        parser.error('provide the narration request and receipt paths')

    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    import numpy as np
    import soundfile as sf
    import torch
    from voxcpm import VoxCPM

    if not torch.backends.mps.is_available():
        raise SystemExit('VoxCPM2 requires PyTorch with MPS available')
    if args.check:
        return

    scenes = json.loads(args.request.read_text(encoding='utf-8'))
    model = VoxCPM.from_pretrained(str(args.model), device='mps', optimize=False, load_denoiser=False)
    rate = model.tts_model.sample_rate
    reference = None
    for number, narration in enumerate(scenes, 1):
        torch.manual_seed(SEED)
        audio = model.generate(
            text=f'({VOICE}){narration}',
            reference_wav_path=str(reference) if reference else None,
            cfg_value=2.0,
            inference_timesteps=10,
        )
        if not audio.size or not np.isfinite(audio).all() or not np.any(audio):
            raise SystemExit(f'Scene {number}: VoxCPM2 returned unusable audio')
        path = args.receipt.parent / f'voxcpm-{number:02d}.wav'
        sf.write(path, audio, rate)
        if reference is None:
            reference = path

    receipt = {
        'profile': 'voxcpm2-v1',
        'engine': 'VoxCPM2',
        'device': 'mps',
        'voice_description': VOICE,
        'reference': 'synthesized first scene',
        'seed': SEED,
        'sample_rate': rate,
        'voxcpm_version': version('voxcpm'),
        'torch_version': torch.__version__,
    }
    args.receipt.write_text(json.dumps(receipt, ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    main()
