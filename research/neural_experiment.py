"""Run pretrained models, train heads and a TCN, then evaluate a locked cohort."""

import argparse
import importlib.metadata
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from research.common import (
    PROBABILITIES, STAGES, choose_ensemble, contextualize, evaluate, fit_temperature,
    fuse, measurement_errors, paired_recording_bootstrap, probabilities, recording_scores, temperature_scale, write_json,
)
from research.feature_experiment import HierarchicalClassifier
from research.hmc_source import OfficialHMC
from research.pretrained import HF_REVISION, MODELS, load_model, predict_recording
from research.raw_data import create_cohort, load_recording
from research.temporal import fit_tcn, predict_tcn


def run(base, source, output, epochs=25):
    import torch

    started = time.monotonic()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'results.json').exists():
        raise FileExistsError('Completed experiment exists; use a new run directory')
    torch.set_num_threads(2)
    torch.manual_seed(42)
    np.random.seed(42)
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    if device != 'cuda':
        raise RuntimeError('Use the connected T4 runtime for this experiment')
    torch.ones(1, device=device).add_(1)
    write_json(output / 'environment.json', {
        'device': torch.cuda.get_device_name(0), 'seed': 42, 'hf_revision': HF_REVISION,
        'packages': {package: importlib.metadata.version(package) for package in ['torch', 'numpy', 'scipy', 'pandas', 'scikit-learn', 'physioex']},
    })
    official_source = OfficialHMC()
    recordings = official_source.recordings()
    write_json(output / 'data_source.json', {
        'dataset': 'PhysioNet HMC v1.1', 'checksum_manifest_sha256': official_source.manifest_sha256,
        'input_storage': 'Local Colab cache of publisher-checksum-verified public files',
        'drive_originals_modified': False,
    })
    split_summary = json.loads((Path(source) / 'split_summary.json').read_text())
    if (output / 'cohort.json').exists():
        cohort = json.loads((output / 'cohort.json').read_text())
    else:
        cohort = create_cohort(recordings, split_summary, output / 'cohort.json')
    models = {name: load_model(name, device) for name in MODELS}
    write_json(output / 'pretrained_provenance.json', {name: item[1] for name, item in models.items()})
    cache = output / 'prediction_cache'
    cache.mkdir(exist_ok=True)
    frames = {}
    predictions = {}
    representations = {}

    def infer(partition):
        partition_frames = []
        partition_probabilities = {name: [] for name in MODELS}
        partition_embeddings = {name: [] for name in MODELS}
        for recording in cohort[partition]:
            cached = cache / f'{recording}.npz'
            metadata_path = cache / f'{recording}.json'
            if cached.exists() and metadata_path.exists():
                metadata = json.loads(metadata_path.read_text())
                if metadata['hf_revision'] != HF_REVISION or metadata['signal_sha256'] != official_source.checksums[recording + '.edf'] or metadata['annotations_sha256'] != official_source.checksums[recording + '_sleepscoring.edf']:
                    raise RuntimeError(f'Stale input/model cache for {recording}')
                with np.load(cached, allow_pickle=False) as values:
                    frame = pd.DataFrame({'subject_id': recording, 'epoch_index': values['epoch_index'],
                                          'timestamp_seconds': values['timestamp_seconds'], 'true_label': values['true_label']})
                    current_predictions = {name: values['prob_' + name] for name in MODELS}
                    current_embeddings = {name: values['embedding_' + name] for name in MODELS}
            else:
                frame, raw, spectrogram, metadata = load_recording(recording, official_source.materialize_pair(recording))
                current_predictions = {}
                current_embeddings = {}
                metadata.update({'hf_revision': HF_REVISION, 'inference': {}})
                for name, (model, provenance) in models.items():
                    values, embedding, timing = predict_recording(model, provenance, frame, raw, spectrogram, device)
                    current_predictions[name] = values
                    current_embeddings[name] = embedding
                    metadata['inference'][name] = timing
                np.savez_compressed(cached, epoch_index=frame.epoch_index.to_numpy(),
                                    timestamp_seconds=frame.timestamp_seconds.to_numpy(), true_label=frame.true_label.to_numpy(),
                                    **{'prob_' + name: value for name, value in current_predictions.items()},
                                    **{'embedding_' + name: value for name, value in current_embeddings.items()})
                write_json(metadata_path, metadata)
            partition_frames.append(frame)
            for name in MODELS:
                partition_probabilities[name].append(current_predictions[name])
                partition_embeddings[name].append(current_embeddings[name])
            write_json(output / 'progress.json', {'phase': 'pretrained_inference', 'partition': partition, 'recording': recording,
                                                  'completed_recordings': len(list(cache.glob('*.npz'))), 'elapsed_seconds': time.monotonic() - started})
            print(f'INFERENCE {partition} {recording} epochs={len(frame)}', flush=True)
        frames[partition] = pd.concat(partition_frames, ignore_index=True)
        predictions[partition] = {name: np.concatenate(values) for name, values in partition_probabilities.items()}
        representations[partition] = {name: np.concatenate(values) for name, values in partition_embeddings.items()}

    infer('train')
    infer('val')
    validation_ids = sorted(frames['val'].subject_id.unique())
    selection_mask = frames['val'].subject_id.isin(validation_ids[::2]).to_numpy()
    calibration_mask = ~selection_mask
    train_labels = frames['train'].true_label.to_numpy(dtype=int)
    heads = {}
    for name in MODELS:
        head = make_pipeline(StandardScaler(), LogisticRegression(C=0.01, class_weight='balanced', max_iter=1000, random_state=42))
        head.fit(representations['train'][name], train_labels)
        heads[name] = head
        joblib.dump(head, output / f'head_{name}.joblib')
        for partition in ['train', 'val']:
            predictions[partition]['head_' + name] = probabilities(head.predict_proba(representations[partition][name]))
    frozen_inputs = {partition: np.concatenate([np.log(np.clip(predictions[partition][name], 1e-7, 1)) for name in MODELS], axis=1) for partition in ['train', 'val']}
    stacker = make_pipeline(StandardScaler(), LogisticRegression(C=0.1, class_weight='balanced', max_iter=1000, random_state=42))
    stacker.fit(frozen_inputs['train'], train_labels)
    joblib.dump(stacker, output / 'frozen_model_stacking.joblib')
    hierarchy = HierarchicalClassifier().fit(contextualize(frozen_inputs['train'], frames['train'], 2), train_labels)
    joblib.dump(hierarchy, output / 'hierarchical_experts.joblib')
    temporal, history = fit_tcn(
        frozen_inputs['train'], frames['train'], frozen_inputs['val'][selection_mask],
        frames['val'].loc[selection_mask].reset_index(drop=True), device, epochs,
    )
    torch.save({'state_dict': temporal.cpu().state_dict(), 'input_features': frozen_inputs['train'].shape[1],
                'models': MODELS, 'external_models_frozen': True}, output / 'temporal_cnn.pt')
    temporal.to(device)
    write_json(output / 'temporal_training.json', history)
    for partition in ['train', 'val']:
        predictions[partition]['frozen_model_stacking'] = probabilities(stacker.predict_proba(frozen_inputs[partition]))
        predictions[partition]['hierarchical_experts'] = hierarchy.predict_proba(contextualize(frozen_inputs[partition], frames[partition], 2))
        predictions[partition]['temporal_cnn'] = predict_tcn(temporal, frozen_inputs[partition], frames[partition], device)
    selection_frame = frames['val'].loc[selection_mask].reset_index(drop=True)
    selection_predictions = {name: values[selection_mask] for name, values in predictions['val'].items()}
    chosen = choose_ensemble(selection_predictions, selection_frame.true_label)
    chosen['temperature'] = fit_temperature(
        fuse([predictions['val'][name][calibration_mask] for name in chosen['names']], chosen['weights']),
        frames['val'].loc[calibration_mask, 'true_label'],
    )
    chosen['selection_recordings'] = validation_ids[::2]
    chosen['calibration_recordings'] = validation_ids[1::2]
    chosen['selected_before_locked_evaluation'] = True
    chosen['selection_scores'] = {name: evaluate(selection_frame, values) for name, values in selection_predictions.items()}
    write_json(output / 'selection.json', chosen)
    print('FROZEN_SELECTION ' + json.dumps({name: weight for name, weight in zip(chosen['names'], chosen['weights']) if weight > 0}), flush=True)
    del frames['train'], predictions['train'], representations['train']
    for partition in ['historical_test', 'locked_test']:
        infer(partition)
        for name, head in heads.items():
            predictions[partition]['head_' + name] = probabilities(head.predict_proba(representations[partition][name]))
        inputs = np.concatenate([np.log(np.clip(predictions[partition][name], 1e-7, 1)) for name in MODELS], axis=1)
        predictions[partition]['frozen_model_stacking'] = probabilities(stacker.predict_proba(inputs))
        predictions[partition]['hierarchical_experts'] = hierarchy.predict_proba(contextualize(inputs, frames[partition], 2))
        predictions[partition]['temporal_cnn'] = predict_tcn(temporal, inputs, frames[partition], device)
    scores = {}
    for partition in ['val', 'historical_test', 'locked_test']:
        frame = frames[partition]
        combined = fuse([predictions[partition][name] for name in chosen['names']], chosen['weights'])
        predictions[partition]['selected_ensemble'] = temperature_scale(combined, chosen['temperature'])
        scores[partition] = {}
        for name, values in predictions[partition].items():
            scores[partition][name] = {'metrics': evaluate(frame, values), 'per_recording': recording_scores(frame, values)}
            if name == 'selected_ensemble':
                scores[partition][name]['sleep_measurement_errors'] = measurement_errors(frame, values)
                exported = frame.copy()
                exported[PROBABILITIES] = values
                exported['prediction'] = values.argmax(axis=1)
                exported.to_csv(output / f'{partition}_predictions.csv', index=False)
        if partition != 'val':
            scores[partition]['selected_ensemble']['paired_comparisons'] = {
                name: paired_recording_bootstrap(frame, predictions[partition]['selected_ensemble'], predictions[partition][name])
                for name in MODELS}
        print('RESULT ' + partition + ' ' + json.dumps(scores[partition]['selected_ensemble']['metrics']), flush=True)
    result = {'cohort': cohort, 'selection': chosen, 'scores': scores, 'elapsed_seconds': time.monotonic() - started,
              'limitations': ['Recording grouping does not establish person independence.',
                              'EDF epoch protocol differs from archived NPZ evaluation; do not compare denominators directly.',
                              'Validation and calibration each use only two recordings.',
                              'Pretrained backbones are frozen; new linear heads, experts, and temporal CNN are trained.',
                              'EEG-only experiment; EOG/EMG fusion and external-dataset transfer remain unevaluated.']}
    write_json(output / 'results.json', result)
    write_json(output / 'progress.json', {'phase': 'complete', 'elapsed_seconds': time.monotonic() - started})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, default=Path('/content/drive/MyDrive/Sleep_Health_Profiling'))
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--epochs', type=int, default=25)
    arguments = parser.parse_args()
    run(arguments.base, arguments.source, arguments.output, arguments.epochs)


if __name__ == '__main__':
    main()
