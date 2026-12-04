"""Inspect the authorized project folder without printing credentials."""

import importlib.metadata
import json
import platform
import shutil
import subprocess
from pathlib import Path


base = Path('/content/drive/MyDrive/Sleep_Health_Profiling')
result = {
    'python': platform.python_version(),
    'drive_mounted': Path('/content/drive/MyDrive').is_dir(),
    'project_exists': base.is_dir(),
    'packages': {},
    'project_directories': {},
}
for package in ['numpy', 'scipy', 'pandas', 'scikit-learn', 'torch', 'tensorflow', 'mne', 'physioex']:
    try:
        result['packages'][package] = importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        result['packages'][package] = None
if shutil.which('nvidia-smi'):
    gpu = subprocess.run(
        ['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader'],
        capture_output=True, text=True, timeout=20,
    )
    result['gpu'] = gpu.stdout.strip()
else:
    result['gpu'] = None
for relative in ['processed/HMC_preprocessed', 'models/HMC_CHECKPOINTS', 'datasets', 'raw', 'data']:
    directory = base / relative
    if directory.is_dir():
        result['project_directories'][relative] = [entry.name for entry in sorted(directory.iterdir())][:180]
if base.is_dir():
    result['project_top_level'] = [entry.name for entry in sorted(base.iterdir())]
print('EEG_RUNTIME:' + json.dumps(result))
