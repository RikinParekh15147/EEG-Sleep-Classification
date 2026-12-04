"""Stop only the detached worker launched by this research task."""

import json
import os
import signal
from pathlib import Path


active = json.loads(Path('/content/eeg_ensemble_active.json').read_text())
pid = int(active['pid'])
command = Path(f'/proc/{pid}/cmdline')
if command.exists():
    arguments = command.read_bytes().split(b'\x00')
    process_state = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[-1].split()[0]
    if process_state == 'Z':
        print('The task-owned worker has already exited.')
    elif b'research.run_worker' not in arguments or os.getpgid(pid) != pid:
        raise RuntimeError('Refused to stop an unrecognized process group')
    else:
        os.killpg(pid, signal.SIGTERM)
print('Stopped only the task-owned detached worker, not the notebook runtime.')
