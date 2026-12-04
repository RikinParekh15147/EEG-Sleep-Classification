"""Pinned PhysioEx models with recording-aware sequence inference."""

import importlib
import json
import time

import numpy as np

from research.common import probabilities, segments, sha256


HF_REPOSITORY = '4rooms/physioex'
HF_REVISION = 'fc362d1976a203f9bf47cd5072845615d573aae2'
MODELS = ['tinysleepnet-supratak', 'seqsleepnet-phan', 'sleeptransformer-phan']


def load_model(name, device):
    import torch
    from huggingface_hub import hf_hub_download

    if name not in MODELS:
        raise ValueError('Unsupported pretrained model')
    config_path = hf_hub_download(HF_REPOSITORY, f'{name}/config.json', revision=HF_REVISION)
    weights_path = hf_hub_download(HF_REPOSITORY, f'{name}/model.pt', revision=HF_REVISION)
    config = json.loads(open(config_path, encoding='utf-8').read())
    if str(config.get('training', {}).get('dataset', '')).lower() not in ['sleepedf', 'mass', 'shhs']:
        raise ValueError('Pretraining dataset is unknown or overlaps the target HMC cohort')
    module_name, class_name = config['model_class'].split(':')
    model = getattr(importlib.import_module(module_name), class_name)(**config['model_kwargs'])
    model.load_state_dict(torch.load(weights_path, map_location='cpu', weights_only=True))
    model.to(device).eval()
    provenance = {'name': name, 'repository': HF_REPOSITORY, 'revision': HF_REVISION,
                  'weights_sha256': sha256(weights_path), 'config': config,
                  'implementation': 'physioex==2.0.7'}
    return model, provenance


def window_indices(count, length, stride):
    if count <= 0 or length <= 0 or stride <= 0 or stride > length:
        raise ValueError('Invalid sequence window configuration')
    if count <= length:
        return [np.minimum(np.arange(length), count - 1)]
    starts = list(range(0, count - length + 1, stride))
    if starts[-1] != count - length:
        starts.append(count - length)
    return [np.arange(start, start + length) for start in starts]


def predict_recording(model, provenance, frame, raw, spectrogram, device, batch_size=4):
    import torch

    config = provenance['config']
    length = int(config['training']['sequence_length'])
    inputs = raw if config['training']['pipeline_preset'] == 'raw' else spectrogram
    if len(inputs) != len(frame) or not np.isfinite(inputs).all():
        raise ValueError('Pretrained inputs are non-finite or misaligned')
    accumulated = np.zeros((len(frame), 5), dtype=np.float64)
    counts = np.zeros(len(frame), dtype=np.int64)
    embeddings = None
    started = time.monotonic()
    with torch.inference_mode():
        for channel in range(inputs.shape[1]):
            for start, end in segments(frame):
                windows = [indices + start for indices in window_indices(end - start, length, max(1, length // 2))]
                for offset in range(0, len(windows), batch_size):
                    selected = windows[offset:offset + batch_size]
                    batch = torch.from_numpy(np.stack([inputs[indices, channel:channel + 1] for indices in selected])).to(device)
                    encoded = model.encode(batch)
                    if provenance['name'] == 'tinysleepnet-supratak':
                        logits = model.clf.clf(encoded)
                    elif provenance['name'] == 'seqsleepnet-phan':
                        logits = model.clf(encoded)
                    else:
                        logits = model.classifier(encoded)
                    values = logits.softmax(dim=-1).cpu().numpy()
                    encoded_values = encoded.cpu().numpy()
                    if embeddings is None:
                        embeddings = np.zeros((len(frame), encoded_values.shape[-1]), dtype=np.float64)
                    for indices, prediction, representation in zip(selected, values, encoded_values):
                        unique, positions = np.unique(indices, return_index=True)
                        accumulated[unique] += prediction[positions]
                        embeddings[unique] += representation[positions]
                        counts[unique] += 1
    if (counts == 0).any():
        raise RuntimeError('Sequence inference left uncovered epochs')
    return (probabilities(accumulated / counts[:, None]),
            (embeddings / counts[:, None]).astype(np.float32),
            {'seconds': time.monotonic() - started, 'channels': inputs.shape[1], 'sequence_length': length})
