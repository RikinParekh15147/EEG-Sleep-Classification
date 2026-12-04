"""EDF annotation alignment and author-matched pretrained EEG inputs."""

from pathlib import Path

import numpy as np
import pandas as pd

from research.common import sha256, write_json


STAGE_MAP = {'Sleep stage W': 0, 'Sleep stage N1': 1, 'Sleep stage N2': 2,
             'Sleep stage N3': 3, 'Sleep stage R': 4}
CHANNELS = ['EEG C4-M1', 'EEG C3-M2']


def validate_edf_size(path):
    path = Path(path)
    with path.open('rb') as handle:
        header = handle.read(256)
        if len(header) != 256 or header[:8].strip() != b'0':
            raise ValueError('Not an EDF header')
        header_bytes = int(header[184:192])
        records = int(header[236:244])
        channels = int(header[252:256])
        if channels <= 0 or header_bytes != 256 * (channels + 1):
            raise ValueError('Invalid EDF header size')
        signal_headers = handle.read(header_bytes - 256)
        if len(signal_headers) != header_bytes - 256:
            raise ValueError('Truncated EDF signal headers')
        offset = 216 * channels
        samples = [int(signal_headers[offset + index * 8:offset + (index + 1) * 8]) for index in range(channels)]
    if any(count <= 0 for count in samples) or records < -1:
        raise ValueError('Invalid EDF sample counts')
    if records >= 0 and path.stat().st_size != header_bytes + 2 * records * sum(samples):
        raise ValueError('EDF size does not match declared sample count; download may be incomplete')


def annotation_epochs(onsets, durations, descriptions, recording_seconds):
    entries = []
    for onset, duration, description in zip(onsets, durations, descriptions):
        stage = STAGE_MAP.get(str(description).strip())
        if stage is None:
            continue
        if not np.isfinite(onset) or not np.isfinite(duration) or onset < 0 or duration < 0:
            raise ValueError('Invalid annotation timing')
        for offset in range(int(np.floor((float(duration) + 1e-6) / 30))):
            start = float(onset) + offset * 30
            if start + 30 <= recording_seconds + 0.01:
                entries.append((start, stage))
    entries.sort()
    if not entries:
        raise ValueError('No complete scored 30-second epochs')
    times = np.array([entry[0] for entry in entries])
    if (np.diff(times) < 29.99).any():
        raise ValueError('Overlapping or duplicate stage annotations')
    return times, np.array([entry[1] for entry in entries], dtype=np.int64)


def spectrogram_epochs(epochs):
    from physioex.data.steps import XSleepNetSpectrogram

    return XSleepNetSpectrogram().compile(100).apply(epochs)


def discover_recordings(root, audit_path=None):
    root = Path(root)
    signals = {}
    scores = {}
    rejected = []
    paths = sorted(set(root.glob('*.edf')) | set((root / 'recordings').glob('*.edf')))
    for path in paths:
        try:
            validate_edf_size(path)
        except (ValueError, OSError) as error:
            rejected.append({'path': str(path.relative_to(root)), 'reason': str(error)})
            continue
        if path.stem.endswith('_sleepscoring'):
            recording = path.stem.removesuffix('_sleepscoring')
            mapping = scores
        else:
            recording = path.stem
            mapping = signals
        if recording in mapping:
            previous = mapping[recording]
            if previous.stat().st_size == path.stat().st_size and sha256(previous) == sha256(path):
                continue
            raise ValueError(f'Conflicting duplicate EDF for {recording}: {previous} and {path}')
        mapping[recording] = path
    matched = {recording: (signals[recording], scores[recording]) for recording in sorted(signals.keys() & scores.keys())}
    if audit_path is not None:
        write_json(audit_path, {'matched_recordings': len(matched), 'rejected_files': rejected})
    return matched


def create_cohort(recordings, split_summary, output, locked_count=20):
    old = split_summary['split_subject_ids']
    previous = set(old['train'] + old['val'] + old['test'])
    if not previous.issubset(recordings):
        raise ValueError('Original cohort EDFs or annotation files are missing')
    additional = sorted(set(recordings) - previous)
    if len(additional) < locked_count:
        raise ValueError('Insufficient new recordings for the requested locked cohort')
    generator = np.random.default_rng(42)
    generator.shuffle(additional)
    cohort = {
        'train': sorted(old['train']), 'val': sorted(old['val']),
        'historical_test': sorted(old['test']), 'locked_test': sorted(additional[:locked_count]),
        'unused_recordings': sorted(additional[locked_count:]),
        'grouping': 'Recording IDs; repeated-person independence has not been established',
        'epoch_protocol': 'Complete 30-second EDF annotations; distinct from stored-NPZ historical metrics',
        'locked_test_policy': 'Reserved before model fitting; evaluate once after validation selection is frozen',
        'seed': 42,
    }
    write_json(output, cohort)
    return cohort


def load_recording(recording, paths, channels=CHANNELS):
    import pyedflib
    from physioex.data.presets import get_preset
    from physioex.data.readers.edf import read_channel, resolve_channels

    signal_path, score_path = paths
    with pyedflib.EdfReader(str(signal_path)) as handle:
        available = list(handle.getSignalLabels())
        rates = {name: float(handle.getSampleFrequency(index)) for index, name in enumerate(available)}
        resolved = resolve_channels(channels, available, rates)
        duration = float(handle.getFileDuration())
        with pyedflib.EdfReader(str(score_path)) as scorer:
            times, labels = annotation_epochs(*scorer.readAnnotations(), duration)
        raw_channels = []
        spectrogram_channels = []
        quality = {}
        for channel in resolved:
            signal, sampling_hz = read_channel(handle, channel)
            if not np.isfinite(signal).all():
                raise ValueError(f'Non-finite EEG samples in {recording}')
            filtered = get_preset('raw').compile(sampling_hz)(signal)
            starts = np.rint(times * 100).astype(int)
            if (starts + 3000 > len(filtered)).any():
                raise ValueError(f'Annotation exceeds available samples in {recording}')
            epochs = np.stack([filtered[start:start + 3000] for start in starts]).astype(np.float32)
            quality[str(channel.physical)] = {
                'flat_epochs': int((epochs.std(axis=1) < 1e-6).sum()),
                'max_absolute_uv': float(np.abs(epochs).max()),
            }
            raw_channels.append(epochs)
            spectrogram_channels.append(spectrogram_epochs(epochs))
    frame = pd.DataFrame({'subject_id': recording, 'epoch_index': np.arange(len(labels)),
                          'timestamp_seconds': times, 'true_label': labels})
    audit = {
        'recording': recording, 'epochs': len(labels), 'duration_seconds': duration,
        'gaps': int((np.abs(np.diff(times) - 30) > 0.01).sum()),
        'channels': list(channels), 'input_units': 'microvolts', 'sampling_hz': 100,
        'signal_sha256': sha256(signal_path), 'annotations_sha256': sha256(score_path),
        'quality': quality,
    }
    return frame, np.stack(raw_channels, axis=1), np.stack(spectrogram_channels, axis=1), audit
