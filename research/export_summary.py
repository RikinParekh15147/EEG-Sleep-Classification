"""Generate a small reviewable summary from completed experiment artifacts."""

import argparse
import json
from pathlib import Path

from research.common import sha256, write_json


def export(source, destination):
    source = Path(source)
    result = json.loads((source / 'results.json').read_text())
    if 'cohort' in result:
        summary = {
            'experiment': 'Pretrained EEG ensemble with newly reserved HMC recordings',
            'source_results_sha256': sha256(source / 'results.json'),
            'cohort': result['cohort'], 'selection': result['selection'], 'scores': result['scores'],
            'limitations': result['limitations'], 'elapsed_seconds': result['elapsed_seconds'],
        }
        matched = source / 'matched_baseline_results.json'
        if matched.exists():
            summary['matched_baseline'] = json.loads(matched.read_text())
        for name in ['environment', 'pretrained_provenance', 'inference_replay', 'worker_status']:
            path = source / (name + '.json')
            if path.exists():
                summary[name] = json.loads(path.read_text())
    else:
        summary = {'experiment': 'Initial spectral and context ensemble',
                   'source_results_sha256': sha256(source / 'results.json'), **result}
    write_json(destination, summary)
    print(destination)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    options = parser.parse_args()
    export(options.source, options.destination)
