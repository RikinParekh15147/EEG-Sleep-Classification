"""Read progress from this experiment only, without touching the runtime kernel."""

import json
from pathlib import Path


active = json.loads(Path('/content/eeg_ensemble_active.json').read_text())
output = Path(active['output'])
process_stat = Path('/proc/' + str(active['pid']) + '/stat')
process_state = process_stat.read_text().rsplit(')', 1)[-1].split()[0] if process_stat.exists() else None
status = {'alive': process_state is not None and process_state != 'Z', 'process_state': process_state, 'output': str(output)}
if (output / 'progress.json').exists():
    status['progress'] = json.loads((output / 'progress.json').read_text())
if (output / 'worker_status.json').exists():
    status['worker'] = json.loads((output / 'worker_status.json').read_text())
print('EEG_STATUS:' + json.dumps(status))
if (output / 'training.log').exists():
    print('\n'.join((output / 'training.log').read_text(errors='replace').splitlines()[-25:]))
