"""Evaluate the retained checkpoint on the exact new EDF benchmark epochs."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.signal import welch
from sklearn.metrics import accuracy_score, classification_report

from research.common import (
    PROBABILITIES, STAGES, evaluate, measurement_errors, paired_recording_bootstrap,
    recording_scores, sha256, write_json,
)
from research.hmc_source import OfficialHMC


CHANNELS = ['EEG F4-M1', 'EEG C4-M1', 'EEG O2-M1', 'EEG C3-M2']


def project_spectral(epochs):
    frequencies, density = welch(epochs, fs=100, nperseg=400, noverlap=200, axis=-1)

    def power(low, high):
        selected = (frequencies >= low) & (frequencies < high)
        return np.trapezoid(density[..., selected], frequencies[selected], axis=-1).mean(axis=1)

    bands = [power(low, high) for low, high in [(0.5, 4), (4, 8), (8, 12), (12, 16), (16, 30)]]
    total = power(0.5, 30)
    return np.stack([band / (total + 1e-12) for band in bands] +
                    [bands[index] / (bands[0] + 1e-12) for index in [3, 1, 2, 4]], axis=1).astype(np.float32)


def run(base, experiment, source):
    import mne
    import tensorflow as tf

    for accelerator in tf.config.list_physical_devices('GPU'):
        tf.config.experimental.set_memory_growth(accelerator, True)
    tf.config.threading.set_intra_op_parallelism_threads(2)
    tf.config.threading.set_inter_op_parallelism_threads(2)
    experiment = Path(experiment)
    checkpoint = Path(base) / 'models/HMC_CHECKPOINTS/best_objective1_model.keras'
    refiner = json.loads((Path(source) / 'refinement_model.json').read_text())
    if sha256(checkpoint) != refiner['checkpoint_sha256']:
        raise ValueError('Retained checkpoint and fitted refiner do not match')
    model = tf.keras.models.load_model(checkpoint, compile=False)
    official_source = OfficialHMC()
    results = {}
    for partition in ['historical_test', 'locked_test']:
        frame = pd.read_csv(experiment / f'{partition}_predictions.csv')
        raw_probabilities = np.empty((len(frame), 5))
        refined_labels = np.empty(len(frame), dtype=int)
        for recording, indices in frame.groupby('subject_id', sort=True).indices.items():
            signal_path, _ = official_source.materialize_pair(recording)
            with mne.io.read_raw_edf(str(signal_path), include=CHANNELS, preload=True, verbose=False) as signal:
                signal.reorder_channels(CHANNELS)
                signal.notch_filter(50, verbose=False)
                signal.filter(0.3, 35, verbose=False)
                signal.resample(100, verbose=False)
                starts = np.rint(frame.iloc[indices].timestamp_seconds.to_numpy() * 100).astype(int)
                if (starts + 3000 > signal.n_times).any():
                    raise ValueError('Benchmark epoch exceeds original signal')
                for offset in range(0, len(indices), 64):
                    positions = indices[offset:offset + 64]
                    epochs = np.stack([signal.get_data(start=start, stop=start + 3000) for start in starts[offset:offset + 64]]).astype(np.float32)
                    stored = ((epochs - epochs.mean(axis=2, keepdims=True)) /
                              (epochs.std(axis=2, keepdims=True) + 1e-6)).astype(np.float32)
                    normalized = ((stored - stored.mean(axis=2, keepdims=True)) /
                                  (stored.std(axis=2, keepdims=True) + 1e-6)).astype(np.float32)
                    evidence = model(normalized, training=False).numpy()
                    alpha = evidence + 1
                    values = alpha / alpha.sum(axis=1, keepdims=True)
                    raw_probabilities[positions] = values
                    labels = values.argmax(axis=1)
                    features = project_spectral(stored)
                    standardized = ((features - np.asarray(refiner['mean'])).astype(np.float32) /
                                    np.asarray(refiner['scale'])).astype(np.float32)
                    decisions = standardized @ np.asarray(refiner['coefficients']) + refiner['intercept']
                    selected = np.isin(labels, [1, 2])
                    labels[selected] = np.where(decisions[selected] > 0, 2, 1)
                    refined_labels[positions] = labels
            print(f'MATCHED_BASELINE {partition} {recording} epochs={len(indices)}', flush=True)
        report = classification_report(frame.true_label, refined_labels, labels=list(range(5)), target_names=STAGES,
                                        output_dict=True, zero_division=0)
        ensemble = frame[PROBABILITIES].to_numpy()
        results[partition] = {
            'raw': evaluate(frame, raw_probabilities),
            'refined_labels': {'accuracy': float(accuracy_score(frame.true_label, refined_labels)),
                               'macro_f1': float(report['macro avg']['f1-score']),
                               'per_class': {stage: report[stage] for stage in STAGES}},
            'raw_per_recording': recording_scores(frame, raw_probabilities),
            'raw_sleep_measurement_errors': measurement_errors(frame, raw_probabilities),
            'refined_sleep_measurement_errors': measurement_errors(frame, np.eye(5)[refined_labels]),
            'ensemble_minus_raw': paired_recording_bootstrap(frame, ensemble, raw_probabilities),
            'ensemble_minus_refined': paired_recording_bootstrap(frame, ensemble, np.eye(5)[refined_labels]),
        }
        exported = frame[['subject_id', 'epoch_index', 'timestamp_seconds', 'true_label']].copy()
        exported[PROBABILITIES] = raw_probabilities
        exported['refined_prediction'] = refined_labels
        exported.to_csv(experiment / f'{partition}_matched_baseline.csv', index=False)
    write_json(experiment / 'matched_baseline_results.json', {
        'checkpoint_sha256': sha256(checkpoint), 'epoch_protocol': 'Exact same EDF timestamps and labels as pretrained experiment',
        'devices': [device.name for device in tf.config.list_physical_devices()],
        'scores': results,
    })


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, default=Path('/content/drive/MyDrive/Sleep_Health_Profiling'))
    parser.add_argument('--experiment', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True)
    arguments = parser.parse_args()
    run(arguments.base, arguments.experiment, arguments.source)
