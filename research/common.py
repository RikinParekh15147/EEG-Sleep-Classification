"""Recording-aware data validation, probability fusion, and evaluation."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from sklearn.metrics import accuracy_score, classification_report, cohen_kappa_score, confusion_matrix, log_loss, roc_auc_score


STAGES = ['Wake', 'N1', 'N2', 'N3', 'REM']
FEATURES = [name + '_relative' for name in ['delta', 'theta', 'alpha', 'sigma', 'beta']] + [
    name + '_delta_ratio' for name in ['sigma', 'theta', 'alpha', 'beta']]
PROBABILITIES = ['prob_' + stage for stage in STAGES]


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False), encoding='utf-8')
    temporary.replace(path)


def sha256(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def probabilities(values, classes=5):
    values = np.asarray(values, dtype=np.float64)
    if values.ndim != 2 or values.shape[1] != classes or not len(values):
        raise ValueError(f'Expected a nonempty probability matrix with {classes} columns')
    if not np.isfinite(values).all() or (values < 0).any() or not np.allclose(values.sum(axis=1), 1, atol=1e-5):
        raise ValueError('Probabilities must be finite, nonnegative, and sum to one')
    return values / values.sum(axis=1, keepdims=True)


def load_tables(directory):
    tables = {}
    seen = set()
    for split in ['train', 'val', 'test']:
        frame = pd.read_csv(Path(directory) / f'{split}_epoch_predictions.csv')
        required = ['subject_id', 'epoch_index', 'timestamp_seconds', 'true_label', *FEATURES, *PROBABILITIES]
        if not set(required).issubset(frame):
            raise ValueError(f'Missing columns in {split}')
        frame = frame.sort_values(['subject_id', 'epoch_index']).reset_index(drop=True)
        if frame.duplicated(['subject_id', 'epoch_index']).any() or frame[required].isna().any().any():
            raise ValueError(f'Duplicate or missing epoch data in {split}')
        numeric = frame[required[1:]].to_numpy(dtype=float)
        if not np.isfinite(numeric).all() or not frame.true_label.isin(range(5)).all():
            raise ValueError(f'Invalid numeric data in {split}')
        if not np.equal(frame.epoch_index, np.floor(frame.epoch_index)).all():
            raise ValueError('Epoch indices must be integers')
        recording_ids = set(frame.subject_id)
        if recording_ids & seen:
            raise ValueError('Recording IDs overlap across partitions')
        seen.update(recording_ids)
        probabilities(frame[PROBABILITIES])
        segments(frame)
        tables[split] = frame
    return tables


def segments(frame):
    if len(frame) == 0:
        raise ValueError('Empty recording table')
    groups = frame.subject_id.to_numpy()
    times = frame.timestamp_seconds.to_numpy(dtype=float)
    epochs = frame.epoch_index.to_numpy(dtype=int)
    if not np.isfinite(times).all():
        raise ValueError('Non-finite timestamps')
    same = groups[1:] == groups[:-1]
    if ((np.diff(times) <= 0) & same).any() or ((np.diff(epochs) <= 0) & same).any():
        raise ValueError('Epochs and timestamps must increase within a recording')
    breaks = (~same) | (np.abs(np.diff(times) - 30) > 0.01) | (np.diff(epochs) != 1)
    edges = np.r_[0, np.flatnonzero(breaks) + 1, len(frame)]
    return [(int(start), int(end)) for start, end in zip(edges[:-1], edges[1:])]


def contextualize(values, frame, radius):
    values = np.asarray(values, dtype=np.float32)
    if values.ndim != 2 or len(values) != len(frame) or radius < 0:
        raise ValueError('Invalid context inputs')
    output = np.empty((len(values), values.shape[1] * (2 * radius + 1)), dtype=np.float32)
    for start, end in segments(frame):
        indices = np.arange(start, end)
        output[start:end] = np.concatenate([
            values[np.clip(indices + offset, start, end - 1)] for offset in range(-radius, radius + 1)
        ], axis=1)
    return output


def compose(coarse, nrem):
    coarse = probabilities(coarse, 3)
    nrem = probabilities(nrem, 3)
    if len(coarse) != len(nrem):
        raise ValueError('Coarse and NREM prediction counts differ')
    return probabilities(np.column_stack([
        coarse[:, 0], coarse[:, 2, None] * nrem, coarse[:, 1],
    ]))


def fuse(predictions, weights):
    weights = np.asarray(weights, dtype=float)
    if len(weights) != len(predictions) or not np.isfinite(weights).all() or (weights < 0).any() or weights.sum() <= 0:
        raise ValueError('Invalid ensemble weights')
    checked = [probabilities(value) for value in predictions]
    if len({value.shape for value in checked}) != 1:
        raise ValueError('Ensemble predictions are not aligned')
    return probabilities(np.average(checked, axis=0, weights=weights))


def macro_f1(truth, prediction):
    report = classification_report(truth, prediction, labels=list(range(5)), output_dict=True, zero_division=0)
    return float(report['macro avg']['f1-score'])


def choose_ensemble(predictions, truth):
    names = sorted(predictions)
    candidates = []
    for index, name in enumerate(names):
        weights = np.eye(len(names))[index]
        candidates.append((macro_f1(truth, predictions[name].argmax(axis=1)), weights))
    best_score, best_weights = max(candidates, key=lambda item: item[0])
    for _ in range(3):
        improved = False
        for index in range(len(names)):
            for fraction in [0.1, 0.25, 0.5, 0.75]:
                weights = (1 - fraction) * best_weights + fraction * np.eye(len(names))[index]
                score = macro_f1(truth, fuse([predictions[name] for name in names], weights).argmax(axis=1))
                if score > best_score + 1e-8:
                    best_score, best_weights, improved = score, weights, True
        if not improved:
            break
    return {'names': names, 'weights': best_weights.tolist(), 'selection_macro_f1': best_score}


def temperature_scale(values, temperature):
    if not np.isfinite(temperature) or temperature <= 0:
        raise ValueError('Temperature must be positive')
    logits = np.log(np.clip(probabilities(values), 1e-12, 1)) / temperature
    logits -= logits.max(axis=1, keepdims=True)
    scaled = np.exp(logits)
    return scaled / scaled.sum(axis=1, keepdims=True)


def fit_temperature(values, truth):
    result = minimize_scalar(
        lambda temperature: log_loss(truth, temperature_scale(values, temperature), labels=list(range(5))),
        bounds=(0.25, 5), method='bounded',
    )
    if not result.success:
        raise RuntimeError('Temperature optimization failed')
    return float(result.x)


def evaluate(frame, values):
    values = probabilities(values)
    if len(frame) != len(values):
        raise ValueError('Evaluation predictions are not aligned')
    truth = frame.true_label.to_numpy(dtype=int)
    predicted = values.argmax(axis=1)
    confidence = values.max(axis=1)
    correct = predicted == truth
    expected_calibration_error = 0.0
    for index in range(10):
        selected = (confidence >= index / 10) & ((confidence < (index + 1) / 10) | ((index == 9) & (confidence <= 1)))
        if selected.any():
            expected_calibration_error += selected.mean() * abs(correct[selected].mean() - confidence[selected].mean())
    report = classification_report(truth, predicted, labels=list(range(5)), target_names=STAGES, output_dict=True, zero_division=0)
    kappa = float(cohen_kappa_score(truth, predicted, labels=list(range(5))))
    error_auc = float(roc_auc_score(~correct, 1 - confidence)) if correct.any() and not correct.all() else None
    ordered_errors = (~correct)[np.argsort(-confidence, kind='stable')]
    return {
        'epochs': len(frame), 'recordings': int(frame.subject_id.nunique()),
        'accuracy': float(accuracy_score(truth, predicted)), 'macro_f1': float(report['macro avg']['f1-score']),
        'kappa': kappa if np.isfinite(kappa) else None,
        'negative_log_likelihood': float(log_loss(truth, values, labels=list(range(5)))),
        'brier_score': float(np.mean(np.sum((values - np.eye(5)[truth]) ** 2, axis=1))),
        'ece': float(expected_calibration_error),
        'error_detection_auroc': error_auc,
        'aurc': float(np.mean(np.cumsum(ordered_errors) / np.arange(1, len(values) + 1))),
        'uncertainty_definition': '1 - maximum final probability',
        'confusion_matrix': confusion_matrix(truth, predicted, labels=list(range(5))).tolist(),
        'per_class': {stage: report[stage] for stage in STAGES},
    }


def architecture(labels, timestamps):
    labels = np.asarray(labels, dtype=int)
    timestamps = np.asarray(timestamps, dtype=float)
    if not len(labels) or len(labels) != len(timestamps) or not np.isin(labels, range(5)).all():
        raise ValueError('Invalid sleep-measurement inputs')
    sleep = np.flatnonzero(labels != 0)
    onset = int(sleep[0]) if len(sleep) else None
    continuous = bool(np.all(np.abs(np.diff(timestamps) - 30) <= 0.01))
    rem = np.flatnonzero(labels == 4)
    transitions = int(np.count_nonzero(np.diff(labels)))
    result = {'TST_minutes': len(sleep) / 2, 'sleep_efficiency_percent': 100 * len(sleep) / len(labels),
              'sleep_onset_latency_min': (timestamps[onset] - timestamps[0]) / 60 if continuous and onset is not None else None,
              'WASO_minutes': float(np.count_nonzero(labels[onset:] == 0) / 2) if continuous and onset is not None else None,
              'REM_latency_min': (timestamps[rem[0]] - timestamps[onset]) / 60 if continuous and len(rem) and onset is not None else None,
              'fragmentation_index': transitions / (len(sleep) / 120) if continuous and len(sleep) else None}
    result.update({stage + '_percent': float(np.count_nonzero(labels == index) * 100 / len(sleep)) if len(sleep) else None
                   for index, stage in enumerate(STAGES[1:], 1)})
    return result


def measurement_errors(frame, values):
    predicted = probabilities(values).argmax(axis=1)
    rows = []
    for recording, indices in frame.groupby('subject_id', sort=True).indices.items():
        indices = np.asarray(indices)
        part = frame.iloc[indices]
        truth = architecture(part.true_label.to_numpy(), part.timestamp_seconds.to_numpy())
        estimated = architecture(predicted[indices], part.timestamp_seconds.to_numpy())
        rows.append({'recording': recording, 'absolute_errors': {
            name: abs(estimated[name] - value) if value is not None and estimated[name] is not None else None
            for name, value in truth.items()}})
    means = {}
    for name in rows[0]['absolute_errors']:
        observed = [row['absolute_errors'][name] for row in rows if row['absolute_errors'][name] is not None]
        means[name] = {'mae': float(np.mean(observed)) if observed else None, 'available_recordings': len(observed)}
    return {'mean_absolute_errors': means, 'per_recording': rows,
            'definitions': 'Evaluated-window efficiency; stage percentages use TST; WASO includes terminal Wake; gaps disable temporal measures'}


def paired_recording_bootstrap(frame, candidate, reference, samples=1000):
    candidate = probabilities(candidate).argmax(axis=1)
    reference = probabilities(reference).argmax(axis=1)
    matrices = []
    for indices in frame.groupby('subject_id', sort=True).indices.values():
        truth = frame.iloc[indices].true_label
        matrices.append([confusion_matrix(truth, candidate[indices], labels=list(range(5))),
                         confusion_matrix(truth, reference[indices], labels=list(range(5)))])
    matrices = np.asarray(matrices, dtype=float)
    generator = np.random.default_rng(42)
    differences = []
    for _ in range(samples):
        pooled = matrices[generator.integers(0, len(matrices), len(matrices))].sum(axis=0)
        accuracy = np.trace(pooled, axis1=1, axis2=2) / pooled.sum(axis=(1, 2))
        denominator = pooled.sum(axis=1) + pooled.sum(axis=2)
        f1 = np.divide(2 * np.diagonal(pooled, axis1=1, axis2=2), denominator,
                       out=np.zeros_like(denominator), where=denominator > 0).mean(axis=1)
        differences.append([accuracy[0] - accuracy[1], f1[0] - f1[1]])
    intervals = np.quantile(differences, [0.025, 0.975], axis=0)
    return {'resampling_unit': 'recording', 'samples': samples,
            'accuracy_difference_95pct': intervals[:, 0].tolist(), 'macro_f1_difference_95pct': intervals[:, 1].tolist()}


def recording_scores(frame, values):
    rows = []
    for recording, indices in frame.groupby('subject_id', sort=True).indices.items():
        indices = np.asarray(indices)
        scores = evaluate(frame.iloc[indices], values[indices])
        rows.append({'recording': recording, **{name: scores[name] for name in ['epochs', 'accuracy', 'macro_f1', 'kappa']}})
    return rows
