"""Replay a saved ensemble and compare it with its original exported outputs."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research.common import PROBABILITIES, write_json
from research.hmc_source import OfficialHMC
from research.predict import predict_bundle
from research.raw_data import load_recording


def verify(bundle, recording='SN009'):
    import torch

    bundle = Path(bundle)
    status = json.loads((bundle / 'worker_status.json').read_text())
    if status['state'] != 'complete':
        raise RuntimeError('Finish the matched evaluation before replay verification')
    torch.set_num_threads(2)
    source = OfficialHMC()
    frame, raw, spectrogram, _ = load_recording(recording, source.materialize_pair(recording))
    expected = pd.read_csv(bundle / 'historical_test_predictions.csv')
    expected = expected.loc[expected.subject_id == recording].reset_index(drop=True)
    if len(expected) != len(frame) or not np.allclose(expected.timestamp_seconds, frame.timestamp_seconds, atol=1e-7):
        raise ValueError('Replay epochs differ from the original evaluation')
    values = predict_bundle(bundle, frame, raw, spectrogram, 'cuda' if torch.cuda.is_available() else 'cpu')
    maximum_error = float(np.max(np.abs(values - expected[PROBABILITIES].to_numpy())))
    agreement = float(np.mean(values.argmax(axis=1) == expected.prediction.to_numpy()))
    if maximum_error > 1e-6 or agreement != 1:
        raise AssertionError(f'Exported model replay failed: probability error={maximum_error}, agreement={agreement}')
    result = {'recording': recording, 'epochs': len(frame), 'maximum_probability_error': maximum_error,
              'label_agreement': agreement, 'retraining_required': False}
    write_json(bundle / 'inference_replay.json', result)
    print('EEG_REPLAY:' + json.dumps(result))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--recording', default='SN009')
    arguments = parser.parse_args()
    verify(arguments.bundle, arguments.recording)
