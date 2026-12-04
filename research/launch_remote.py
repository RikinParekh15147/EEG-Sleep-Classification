"""Launch an isolated GPU experiment with durable logs and checkpoints."""

import json
import os
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path


root = Path('/content/eeg_pretrained_source')
root.mkdir(exist_ok=True)
with zipfile.ZipFile('/content/eeg_ensemble_source.zip') as archive:
    for member in archive.infolist():
        if not (root / member.filename).resolve().is_relative_to(root.resolve()):
            raise ValueError('Unsafe source archive')
    archive.extractall(root)
stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
project = Path('/content/drive/MyDrive/Sleep_Health_Profiling')
if not (project / 'Data/HMC').is_dir():
    raise RuntimeError('Mount the project Drive before launching an experiment')
output = project / 'Features/pretrained_ensemble' / stamp
output.mkdir(parents=True, exist_ok=False)
environment = dict(os.environ)
environment.update({'PYTHONPATH': '/content/eeg_ensemble_dependencies:' + str(root),
                    'OMP_NUM_THREADS': '2', 'MKL_NUM_THREADS': '2', 'TOKENIZERS_PARALLELISM': 'false'})
command = [sys.executable, '-u', '-m', 'research.run_worker',
           '--source', str(root / 'refinement_artifacts/verified'), '--output', str(output)]
with (output / 'training.log').open('w') as log:
    process = subprocess.Popen(command, cwd=root, env=environment, stdout=log, stderr=log, start_new_session=True)
status = {'pid': process.pid, 'output': str(output), 'log': str(output / 'training.log')}
Path('/content/eeg_ensemble_active.json').write_text(json.dumps(status))
(output / 'launch.json').write_text(json.dumps(status, indent=2))
print('EEG_LAUNCHED:' + json.dumps(status))
