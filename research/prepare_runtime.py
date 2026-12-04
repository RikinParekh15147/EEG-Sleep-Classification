"""Install research-only dependencies and inspect the authorized EDF directory."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path


target = Path('/content/eeg_ensemble_dependencies')
target.mkdir(exist_ok=True)
packages = ['physioex==2.0.7', 'torchinfo', 'pyedflib', 'mne', 'huggingface-hub', 'hf-xet',
            'safetensors', 'loguru', 'einops', 'rich', 'skorch', 'braindecode', 'captum']
modules = ['physioex', 'torchinfo', 'pyedflib', 'mne', 'huggingface_hub', 'hf_xet',
           'safetensors', 'loguru', 'einops', 'rich', 'skorch', 'braindecode', 'captum']
if not all((target / module).is_dir() for module in modules):
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', '--no-deps',
                    '--target', str(target), *packages], check=True)
sys.path.insert(0, str(target))
importlib.invalidate_caches()
import torch
torch.set_num_threads(2)
from physioex.models import load_from_pretrained
from physioex.data.presets import get_preset

base = Path('/content/drive/MyDrive/Sleep_Health_Profiling/Data/HMC')
edfs = sorted(base.glob('*.edf')) if base.is_dir() else []
print('EEG_SETUP:' + json.dumps({
    'dependencies': str(target), 'torch': torch.__version__,
    'edf_count': len(edfs), 'edf_examples': [str(path) for path in edfs[:8]],
    'raw_pipeline': get_preset('raw').spec(),
    'spectrogram_pipeline': get_preset('seqsleepnet').spec(),
}))
