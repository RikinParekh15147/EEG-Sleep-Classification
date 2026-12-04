"""Prepare and verify the isolated runtime before starting the experiment."""

import os
import json
import subprocess
import sys
from pathlib import Path


root = Path(__file__).resolve().parents[1]
options = dict(zip(sys.argv[1::2], sys.argv[2::2]))
output = Path(options['--output'])
commands = [
    ('dependencies', [sys.executable, str(root / 'research/prepare_runtime.py')]),
    ('tests', [sys.executable, '-m', 'unittest', 'discover', '-s', str(root / 'research/tests'), '-v']),
    ('model_experiment', [sys.executable, '-u', '-m', 'research.neural_experiment', *sys.argv[1:]]),
    ('matched_baseline', [sys.executable, '-u', '-m', 'research.baseline', '--experiment', options['--output'], '--source', options['--source']]),
]
for phase, command in commands:
    (output / 'worker_status.json').write_text(json.dumps({'phase': phase, 'state': 'running'}))
    result = subprocess.run(command, cwd=root, env=os.environ)
    if result.returncode:
        (output / 'worker_status.json').write_text(json.dumps({'phase': phase, 'state': 'failed', 'exit_code': result.returncode}))
        raise SystemExit(result.returncode)
(output / 'worker_status.json').write_text(json.dumps({'phase': 'complete', 'state': 'complete'}))
