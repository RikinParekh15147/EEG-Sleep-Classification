"""Run final tests and exported-model replay in separate research processes."""

import json
import os
import subprocess
import sys
from pathlib import Path


root = Path('/content/eeg_pretrained_source')
active = json.loads(Path('/content/eeg_ensemble_active.json').read_text())
environment = dict(os.environ)
environment.update({'PYTHONPATH': '/content/eeg_ensemble_dependencies:' + str(root),
                    'OMP_NUM_THREADS': '2', 'MKL_NUM_THREADS': '2'})
tests = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', str(root / 'research/tests'), '-v'],
                       cwd=root, env=environment, capture_output=True, text=True)
report = tests.stdout + tests.stderr
(Path(active['output']) / 'test_report.txt').write_text(report)
print('\n'.join(report.splitlines()[-5:]))
tests.check_returncode()
replay = subprocess.run([sys.executable, '-m', 'research.verify_bundle', '--bundle', active['output']],
                        cwd=root, env=environment, capture_output=True, text=True)
print(replay.stdout)
if replay.returncode:
    print(replay.stderr)
replay.check_returncode()
