"""Train grouped spectral baselines, NREM experts, stacking, and soft voting."""

import argparse
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from research.common import (
    FEATURES, PROBABILITIES, STAGES, choose_ensemble, compose, contextualize,
    evaluate, fit_temperature, fuse, load_tables, probabilities, recording_scores,
    sha256, temperature_scale, write_json,
)


class HierarchicalClassifier:
    def __init__(self):
        self.coarse = HistGradientBoostingClassifier(max_iter=120, max_leaf_nodes=15, l2_regularization=5, class_weight='balanced', random_state=42)
        self.nrem = clone(self.coarse)

    def fit(self, features, labels):
        labels = np.asarray(labels)
        if set(labels) != set(range(5)):
            raise ValueError('All five stages must occur in hierarchy training')
        merged = np.where(labels == 0, 0, np.where(labels == 4, 1, 2))
        self.coarse.fit(features, merged)
        selected = (labels >= 1) & (labels <= 3)
        self.nrem.fit(features[selected], labels[selected] - 1)
        return self

    def predict_proba(self, features):
        return compose(self.coarse.predict_proba(features), self.nrem.predict_proba(features))


def spectral_matrix(frame):
    values = frame[FEATURES].to_numpy(dtype=np.float32)
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError('Spectral powers and ratios must be finite and nonnegative')
    return np.log1p(values)


def run(source, output, folds=4):
    output = Path(output)
    if output.exists() and any(output.iterdir()):
        raise FileExistsError('Use a new output directory; completed experiments are immutable')
    output.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    tables = load_tables(source)
    validation_ids = sorted(tables['val'].subject_id.unique())
    if len(validation_ids) < 4:
        raise ValueError('Need at least four validation recordings for separate selection and calibration')
    selection_ids = validation_ids[::2]
    calibration_ids = validation_ids[1::2]
    selection = tables['val'].subject_id.isin(selection_ids).to_numpy()
    calibration = tables['val'].subject_id.isin(calibration_ids).to_numpy()
    protocol = {
        'seed': 42, 'class_order': STAGES,
        'training_ids': sorted(tables['train'].subject_id.unique()),
        'selection_ids': selection_ids, 'calibration_ids': calibration_ids,
        'historical_test_ids': sorted(tables['test'].subject_id.unique()),
        'test_status': 'Exploratory historical cohort, already examined in earlier project development',
        'context': 'Offline bidirectional features; reset at recording boundaries and gaps',
        'folds': folds, 'selection_metric': 'macro_f1',
        'source_sha256': {split: sha256(Path(source) / f'{split}_epoch_predictions.csv') for split in tables},
    }
    write_json(output / 'protocol.json', protocol)
    spectral = {split: spectral_matrix(frame) for split, frame in tables.items()}
    context = {split: contextualize(spectral[split], frame, 2) for split, frame in tables.items()}
    labels = tables['train'].true_label.to_numpy(dtype=int)
    estimators = {
        'spectral_logistic': (make_pipeline(StandardScaler(), LogisticRegression(C=0.1, class_weight='balanced', max_iter=1000, random_state=42)), spectral),
        'spectral_trees': (ExtraTreesClassifier(n_estimators=160, min_samples_leaf=5, max_features=0.8, class_weight='balanced', n_jobs=2, random_state=42), spectral),
        'context_boosting': (HistGradientBoostingClassifier(max_iter=150, max_leaf_nodes=15, learning_rate=0.06, l2_regularization=5, class_weight='balanced', random_state=42), context),
        'hierarchical_context': (HierarchicalClassifier(), context),
    }
    predictions = {split: {'retained_transformer': frame[PROBABILITIES].to_numpy()} for split, frame in tables.items()}
    timings = {}
    for name, (estimator, features) in estimators.items():
        step = time.monotonic()
        estimator.fit(features['train'], labels)
        joblib.dump(estimator, output / f'{name}.joblib')
        for split in tables:
            predictions[split][name] = probabilities(estimator.predict_proba(features[split]))
        timings[name] = time.monotonic() - step
        print(f'{name}: selection macro F1={evaluate(tables["val"].loc[selection], predictions["val"][name][selection])["macro_f1"]:.4f}', flush=True)
    fold_rows = []
    out_of_fold = []
    for name in ['spectral_trees', 'context_boosting']:
        estimator, features = estimators[name]
        held_out = np.full((len(labels), 5), np.nan)
        for fold, (training, validation) in enumerate(GroupKFold(n_splits=folds).split(labels, labels, tables['train'].subject_id)):
            fitted = clone(estimator).fit(features['train'][training], labels[training])
            held_out[validation] = fitted.predict_proba(features['train'][validation])
            fold_rows.append({'model': name, 'fold': fold,
                              'training_ids': sorted(tables['train'].iloc[training].subject_id.unique()),
                              'held_out_ids': sorted(tables['train'].iloc[validation].subject_id.unique())})
        out_of_fold.append(probabilities(held_out))
    write_json(output / 'folds.json', fold_rows)
    stacked = make_pipeline(StandardScaler(), LogisticRegression(C=0.1, class_weight='balanced', max_iter=1000, random_state=42))
    stacked.fit(np.concatenate([np.log(np.clip(values, 1e-7, 1)) for values in out_of_fold], axis=1), labels)
    joblib.dump(stacked, output / 'oof_stacking.joblib')
    for split in tables:
        inputs = [predictions[split][name] for name in ['spectral_trees', 'context_boosting']]
        predictions[split]['oof_stacking'] = probabilities(stacked.predict_proba(np.concatenate([np.log(np.clip(values, 1e-7, 1)) for values in inputs], axis=1)))
    np.savez_compressed(output / 'oof_predictions.npz', probabilities=np.stack(out_of_fold), labels=labels)
    chosen = choose_ensemble({name: values[selection] for name, values in predictions['val'].items()}, tables['val'].loc[selection, 'true_label'])
    chosen['temperature'] = fit_temperature(
        fuse([predictions['val'][name][calibration] for name in chosen['names']], chosen['weights']),
        tables['val'].loc[calibration, 'true_label'],
    )
    write_json(output / 'selection.json', chosen)
    for split in tables:
        combined = fuse([predictions[split][name] for name in chosen['names']], chosen['weights'])
        predictions[split]['selected_ensemble'] = temperature_scale(combined, chosen['temperature'])
    scores = {}
    for name, values in predictions['test'].items():
        scores[name] = {'historical_test': evaluate(tables['test'], values),
                        'per_recording': recording_scores(tables['test'], values)}
        prediction_frame = tables['test'][['subject_id', 'epoch_index', 'timestamp_seconds', 'true_label']].copy()
        prediction_frame[PROBABILITIES] = values
        prediction_frame['prediction'] = values.argmax(axis=1)
        prediction_frame.to_csv(output / f'{name}_test_predictions.csv', index=False)
    for split in tables:
        np.savez_compressed(output / f'{split}_probabilities.npz', **predictions[split])
    raw_predictions = tables['test'].raw_prediction.to_numpy(dtype=int)
    refined_predictions = tables['test'].refined_prediction.to_numpy(dtype=int)
    scores['documented_label_baselines'] = {
        'raw_accuracy': float(np.mean(raw_predictions == tables['test'].true_label)),
        'refined_accuracy': float(np.mean(refined_predictions == tables['test'].true_label)),
        'note': 'Original refined labels have no recalibrated five-class probability output',
    }
    result = {'protocol': protocol, 'selection': chosen, 'scores': scores,
              'training_seconds': timings, 'elapsed_seconds': time.monotonic() - started}
    write_json(output / 'results.json', result)
    print(json.dumps({name: {'accuracy': value['historical_test']['accuracy'], 'macro_f1': value['historical_test']['macro_f1']} for name, value in scores.items() if 'historical_test' in value}), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path('refinement_artifacts/verified'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--folds', type=int, default=4)
    arguments = parser.parse_args()
    run(arguments.source, arguments.output, arguments.folds)


if __name__ == '__main__':
    from research.feature_experiment import main as module_main
    module_main()
