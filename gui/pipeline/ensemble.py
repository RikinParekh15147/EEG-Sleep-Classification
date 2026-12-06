"""Desktop ensemble adapter. Uses the fitted research bundle, never trains."""
import hashlib
import importlib.metadata
import json
import subprocess
import sys
from pathlib import Path


def verify_bundle(bundle, expected):
    if not expected:
        raise ValueError('The ensemble has no trusted artifact manifest')
    for name, digest in expected.items():
        file = bundle / name
        if not file.is_file():
            raise FileNotFoundError('Missing fitted ensemble artifact: ' + name)
        with file.open('rb') as handle:
            actual = hashlib.file_digest(handle, 'sha256').hexdigest()
        if actual != digest:
            raise ValueError('Fitted ensemble artifact hash differs: ' + name)


def prepare_runtime(bundle, progress):
    """Install into an isolated target; leave the notebook's packages intact."""
    import importlib
    environment = json.loads((bundle / 'environment.json').read_text())
    target = Path('/content/eeg_sleep_ensemble_runtime')
    required = {name: environment['packages'][name] for name in ['numpy', 'scipy', 'pandas', 'scikit-learn', 'physioex']}
    manifest = target / 'desktop-environment.json'
    if not manifest.exists() or json.loads(manifest.read_text()) != required:
        progress('Preparing isolated ensemble dependencies', 4)
        target.mkdir(parents=True, exist_ok=True)
        packages = [name + '==' + version for name, version in required.items()]
        packages += ['joblib', 'threadpoolctl', 'python-dateutil', 'pytz', 'tzdata', 'six',
                     'torchinfo', 'pyedflib', 'mne', 'huggingface-hub', 'hf-xet', 'safetensors',
                     'loguru', 'einops', 'rich', 'skorch', 'braindecode', 'captum']
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', '--no-deps',
                        '--upgrade', '--target', str(target), *packages], check=True)
        manifest.write_text(json.dumps(required))
    sys.path.insert(0, str(target))
    importlib.invalidate_caches()
    for package, version in required.items():
        if importlib.metadata.version(package) != version:
            raise RuntimeError('Ensemble dependency mismatch: ' + package + ' requires ' + version)
    import torch
    if torch.__version__ != environment['packages']['torch']:
        raise RuntimeError('Ensemble requires the recorded PyTorch version ' + environment['packages']['torch'] + '; connected runtime has ' + torch.__version__)
    torch.set_num_threads(2)
    return 'cuda' if torch.cuda.is_available() else 'cpu'


def inference(config, out, progress, check_cancel):
    from core import STAGES, classification, calibration
    from refinement import sleep_architecture
    settings = config['settings']
    bundle = Path(settings['ensemblePath'])
    verify_bundle(bundle, config['ensembleHashes'])
    device = prepare_runtime(bundle, progress)
    from research.predict import predict_bundle
    from research.raw_data import load_recording, validate_edf_size
    from research.hmc_source import OfficialHMC
    predictions, signals, biomarkers, audits = [], {}, [], []
    for number, item in enumerate(config['inputs']):
        check_cancel()
        sid = item['id']
        progress('Reading ensemble EDF input: ' + sid, 8 + 70 * number / len(config['inputs']))
        signal = Path(item['path'])
        scoring = Path(item['scoringPath']) if item.get('scoringPath') else None
        if item['source'] == 'project' and (not signal.is_file() or scoring is None or not scoring.is_file()):
            signal, scoring = OfficialHMC().materialize_pair(sid)
        if signal.suffix.lower() != '.edf' or scoring is None or not scoring.is_file():
            raise ValueError('Ensemble inference requires a signal EDF and matching scoring EDF')
        for file in [signal, scoring]:
            validate_edf_size(file)
        frame, raw, spectrogram, audit = load_recording(sid, (signal, scoring))
        check_cancel()
        values = predict_bundle(bundle, frame, raw, spectrogram, device, check_cancel=check_cancel)
        labels = values.argmax(axis=1)
        for i, record in enumerate(frame.to_dict('records')):
            confidence = float(values[i].max())
            predictions.append({**record, **{ 'prob_' + stage: float(values[i, j]) for j, stage in enumerate(STAGES)},
                                'ensemble_prediction': int(labels[i]), 'confidence': confidence, 'uncertainty': 1 - confidence})
        signals[sid] = {'recording_id': sid, 'epoch_index': 0, 'channels': audit['channels'],
                        'start_seconds': float(frame.timestamp_seconds.iloc[0]), 'processed': raw[0, :, ::3].tolist(),
                        'processed_sampling_hz': 100 / 3, 'processed_unit': 'µV · author-matched filtered signal'}
        biomarkers.append({'subject_id': sid, 'source': 'ensemble', **sleep_architecture(labels.tolist(), frame.timestamp_seconds.tolist())})
        audits.append(audit)
        del raw, spectrogram
    check_cancel()
    progress('Building ensemble results and evaluation', 85)
    truth = [int(row['true_label']) for row in predictions]
    stages = [row['ensemble_prediction'] for row in predictions]
    metrics, report, matrix = classification(truth, stages)
    metrics['test_subjects'] = len(config['inputs'])
    values = [[row['prob_' + s] for s in STAGES] for row in predictions]
    cal, bins, risk = calibration(truth, values, [row['uncertainty'] for row in predictions])
    cal.update({'uncertainty_definition': '1 − maximum calibrated probability', 'probabilities_calibrated': True,
                'ece': cal['ECE_10_equal_width_bins'], 'error_detection_auroc': cal['error_detection_AUROC']})
    confusion = [{'stage': STAGES[i], **dict(zip(STAGES, row))} for i, row in enumerate(matrix)]
    result = {'run_id': config['id'], 'model_id': 'ensemble-v1', 'model_name': 'Pretrained sleep ensemble',
              'epoch_protocol': 'Complete scored 30-second EDF intervals; author-matched PhysioEx presets',
              'uncertainty_definition': cal['uncertainty_definition'], 'bundle_hashes': config['ensembleHashes'],
              'reference_available': False, 'device': device,
              'environment': json.loads((bundle / 'environment.json').read_text()),
              'selection': json.loads((bundle / 'selection.json').read_text()), 'input_audits': audits,
              'limitations': ['Research output; no external clinical validation.', 'No ensemble-compatible reference profile.', 'Annotations select evaluated intervals; labels are used only for evaluation.']}
    data = {'result': result, 'metrics': {'ensemble': metrics}, 'variants': {'ensemble': {'metrics': metrics, 'report': report, 'confusion': confusion}},
            'predictions': predictions, 'profiles': [], 'reference': [], 'biomarkers': biomarkers, 'rawReport': [],
            'refinedReport': [], 'confusion': [], 'refinedConfusion': [], 'calibration': cal, 'calibrationBins': bins,
            'riskCoverage': risk[::max(1, len(risk) // 150)], 'training': [], 'signals': signals}
    import csv
    def dump(file, value):
        file.write_text(json.dumps(value, indent=2, allow_nan=False), encoding='utf8')
    def write_csv(file, rows):
        with file.open('w', newline='', encoding='utf8') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    dump(out / 'run-data.json', data)
    dump(out / 'final_results.json', result)
    dump(out / 'input_audits.json', audits)
    dump(out / 'overall_metrics.json', data['metrics'])
    write_csv(out / 'ensemble_predictions.csv', predictions)
    return result
