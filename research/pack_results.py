"""Package completed experiment outputs without raw EEG or embedding caches."""

import json
import hashlib
import zipfile
from pathlib import Path


active = json.loads(Path('/content/eeg_ensemble_active.json').read_text())
output = Path(active['output'])
status = json.loads((output / 'worker_status.json').read_text())
if status.get('state') != 'complete':
    raise RuntimeError('The experiment and its matched baseline must finish before packaging')
destination = Path('/content/eeg_ensemble_results.zip')
with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as archive:
    for path in sorted(output.rglob('*')):
        if not path.is_file() or path.suffix == '.npz':
            continue
        archive.write(path, str(path.relative_to(output)))
print('EEG_RESULTS_BUNDLE:' + json.dumps({'path': str(destination), 'bytes': destination.stat().st_size,
                                       'sha256': hashlib.sha256(destination.read_bytes()).hexdigest()}))
result = json.loads((output / 'results.json').read_text())
baseline = json.loads((output / 'matched_baseline_results.json').read_text())
for partition in ['historical_test', 'locked_test']:
    selected = result['scores'][partition]['selected_ensemble']
    matched = baseline['scores'][partition]
    print('EEG_FINAL_METRICS:' + json.dumps({
        'partition': partition,
        'selected_ensemble': {name: selected['metrics'][name] for name in ['epochs', 'recordings', 'accuracy', 'macro_f1', 'ece']},
        'retained_raw': {name: matched['raw'][name] for name in ['accuracy', 'macro_f1']},
        'retained_refined': {name: matched['refined_labels'][name] for name in ['accuracy', 'macro_f1']},
        'paired_bootstrap_vs_refined': matched['ensemble_minus_refined'],
    }))
