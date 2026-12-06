"""Apply the frozen research ensemble to an HMC recording without retraining."""

import argparse
import importlib.metadata
import json
from pathlib import Path

import joblib
import numpy as np

from research.common import PROBABILITIES, contextualize, fuse, probabilities, temperature_scale
from research.hmc_source import OfficialHMC
from research.pretrained import HF_REVISION, MODELS, load_model, predict_recording
from research.raw_data import load_recording
from research.temporal import create_tcn, predict_tcn


def predict_bundle(bundle, frame, raw, spectrogram, device, check_cancel=None):
    import torch

    bundle = Path(bundle)
    environment = json.loads((bundle / 'environment.json').read_text())
    expected = environment['packages']['scikit-learn']
    if importlib.metadata.version('scikit-learn') != expected:
        raise RuntimeError(f'Load the fitted estimators with scikit-learn=={expected}, matching their training environment')
    provenance = json.loads((bundle / 'pretrained_provenance.json').read_text())
    if any(item['revision'] != HF_REVISION for item in provenance.values()):
        raise ValueError('The artifact bundle uses a different pretrained revision')
    chosen = json.loads((bundle / 'selection.json').read_text())
    active = {name for name, weight in zip(chosen['names'], chosen['weights']) if weight > 0}
    outputs = {}
    representations = {}
    for name in MODELS:
        if check_cancel:
            check_cancel()
        model, metadata = load_model(name, device)
        if metadata['weights_sha256'] != provenance[name]['weights_sha256']:
            raise ValueError('Pretrained weight hash differs from the saved experiment')
        outputs[name], representations[name], _ = predict_recording(model, metadata, frame, raw, spectrogram, device)
        if check_cancel:
            check_cancel()
        del model
    for name in MODELS:
        if 'head_' + name in active:
            estimator = joblib.load(bundle / f'head_{name}.joblib')
            outputs['head_' + name] = probabilities(estimator.predict_proba(representations[name]))
    inputs = np.concatenate([np.log(np.clip(outputs[name], 1e-7, 1)) for name in MODELS], axis=1)
    if 'frozen_model_stacking' in active:
        estimator = joblib.load(bundle / 'frozen_model_stacking.joblib')
        outputs['frozen_model_stacking'] = probabilities(estimator.predict_proba(inputs))
    if 'hierarchical_experts' in active:
        estimator = joblib.load(bundle / 'hierarchical_experts.joblib')
        outputs['hierarchical_experts'] = probabilities(estimator.predict_proba(contextualize(inputs, frame, 2)))
    if 'temporal_cnn' in active:
        checkpoint = torch.load(bundle / 'temporal_cnn.pt', map_location='cpu', weights_only=True)
        temporal = create_tcn(checkpoint['input_features'])
        temporal.load_state_dict(checkpoint['state_dict'])
        outputs['temporal_cnn'] = predict_tcn(temporal.to(device), inputs, frame, device)
    names = [name for name in chosen['names'] if name in active]
    weights = [weight for name, weight in zip(chosen['names'], chosen['weights']) if name in active]
    return temperature_scale(fuse([outputs[name] for name in names], weights), chosen['temperature'])


def main():
    import torch

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--recording', required=True)
    parser.add_argument('--output', type=Path, required=True)
    arguments = parser.parse_args()
    if arguments.output.exists():
        raise FileExistsError('Choose a new prediction output file')
    torch.set_num_threads(2)
    source = OfficialHMC()
    frame, raw, spectrogram, _ = load_recording(arguments.recording, source.materialize_pair(arguments.recording))
    values = predict_bundle(arguments.bundle, frame, raw, spectrogram, 'cuda' if torch.cuda.is_available() else 'cpu')
    exported = frame[['subject_id', 'epoch_index', 'timestamp_seconds']].copy()
    exported[PROBABILITIES] = values
    exported['prediction'] = values.argmax(axis=1)
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    exported.to_csv(arguments.output, index=False)
    print(json.dumps({'output': str(arguments.output), 'epochs': len(exported)}))


if __name__ == '__main__':
    main()
