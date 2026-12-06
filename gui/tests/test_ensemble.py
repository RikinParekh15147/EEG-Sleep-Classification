"""Artifact integrity and model adapter checks without a GPU or downloads."""
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

PIPELINE = Path(__file__).resolve().parents[1] / 'pipeline'
spec = importlib.util.spec_from_file_location('desktop_ensemble', PIPELINE / 'ensemble.py')
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


class EnsembleIntegrityTests(unittest.TestCase):
    def test_adapter_exports_final_probabilities_and_no_legacy_reference(self):
        import types
        class Values(list):
            def tolist(self):
                return list(self)
            def max(self):
                return max(self)
        class Probabilities:
            rows = [[.8, .05, .05, .05, .05], [.05, .05, .8, .05, .05]]
            def argmax(self, axis):
                return Values([0, 2])
            def __getitem__(self, index):
                return self.rows[index[0]][index[1]] if isinstance(index, tuple) else Values(self.rows[index])
        class Raw:
            def __getitem__(self, index):
                return Values([[1.0, 2.0], [3.0, 4.0]])
        times = Values([0.0, 30.0])
        times.iloc = times
        frame = types.SimpleNamespace(timestamp_seconds=times, to_dict=lambda _: [
            {'subject_id': 'SN009', 'epoch_index': 0, 'timestamp_seconds': 0.0, 'true_label': 0},
            {'subject_id': 'SN009', 'epoch_index': 1, 'timestamp_seconds': 30.0, 'true_label': 2}])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ['signal.edf', 'score.edf']:
                (root / name).write_bytes(b'fake input; loader mocked')
            for name in ['environment.json', 'selection.json']:
                (root / name).write_text('{}')
            out = root / 'artifacts'
            out.mkdir()
            config = {'id': 'run-test', 'ensembleHashes': {'trusted': 'hash'}, 'settings': {'ensemblePath': str(root)},
                      'inputs': [{'id': 'SN009', 'source': 'local', 'path': str(root / 'signal.edf'), 'scoringPath': str(root / 'score.edf')}]}
            predictor = types.ModuleType('research.predict')
            from unittest.mock import Mock
            predictor.predict_bundle = Mock(return_value=Probabilities())
            loader = types.ModuleType('research.raw_data')
            loader.validate_edf_size = lambda _: None
            loader.load_recording = lambda *_: (frame, Raw(), object(), {'channels': ['C4-M1', 'C3-M2']})
            source = types.ModuleType('research.hmc_source')
            source.OfficialHMC = Mock(side_effect=AssertionError('Local inputs must not download'))
            original_path = list(sys.path)
            sys.path.insert(0, str(PIPELINE))
            checks = []
            try:
                with patch.object(adapter, 'verify_bundle'), patch.object(adapter, 'prepare_runtime', return_value='cpu'), patch.dict(sys.modules, {'research.predict': predictor, 'research.raw_data': loader, 'research.hmc_source': source}):
                    result = adapter.inference(config, out, lambda *_: None, lambda: checks.append(True))
            finally:
                sys.path[:] = original_path
            data = json.loads((out / 'run-data.json').read_text())
            self.assertEqual(result['model_id'], 'ensemble-v1')
            self.assertEqual(data['metrics']['ensemble']['accuracy'], 1.0)
            self.assertEqual(data['profiles'], [])
            self.assertFalse(result['reference_available'])
            self.assertEqual(data['predictions'][1]['ensemble_prediction'], 2)
            self.assertAlmostEqual(data['predictions'][1]['uncertainty'], .2)
            self.assertTrue((out / 'ensemble_predictions.csv').exists())
            self.assertGreaterEqual(len(checks), 3)
            self.assertIn('check_cancel', predictor.predict_bundle.call_args.kwargs)

    def test_recorded_torch_mismatch_is_rejected_before_inference(self):
        import types
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            required = {name: '1.0' for name in ['numpy', 'scipy', 'pandas', 'scikit-learn', 'physioex']}
            (root / 'environment.json').write_text(json.dumps({'packages': {**required, 'torch': 'expected-torch'}}))
            cache = root / 'runtime'
            cache.mkdir()
            (cache / 'desktop-environment.json').write_text(json.dumps(required))
            real_path = Path
            def runtime_path(value):
                return cache if value == '/content/eeg_sleep_ensemble_runtime' else real_path(value)
            original_path = list(sys.path)
            try:
                with patch.object(adapter, 'Path', side_effect=runtime_path), patch.object(adapter.importlib.metadata, 'version', return_value='1.0'), patch.dict(sys.modules, {'torch': types.SimpleNamespace(__version__='different-torch')}):
                    with self.assertRaisesRegex(RuntimeError, 'recorded PyTorch version expected-torch'):
                        adapter.prepare_runtime(root, lambda *_: None)
            finally:
                sys.path[:] = original_path

    def test_bundle_refuses_modified_estimators_before_deserialization(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'head.joblib').write_bytes(b'trusted')
            digest = hashlib.sha256(b'trusted').hexdigest()
            adapter.verify_bundle(root, {'head.joblib': digest})
            (root / 'head.joblib').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'hash differs'):
                adapter.verify_bundle(root, {'head.joblib': digest})

    def test_bundle_requires_all_artifacts_and_a_trusted_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(ValueError):
                adapter.verify_bundle(root, {})
            with self.assertRaises(FileNotFoundError):
                adapter.verify_bundle(root, {'missing.joblib': '0' * 64})

    def test_committed_hashes_match_fitted_research_bundle(self):
        project = PIPELINE.parents[1]
        bundle = project / 'research/runs/pretrained-v1'
        if not bundle.exists():
            self.skipTest('Local fitted research bundle not present')
        hashes = json.loads((project / 'gui/data/ensemble/bundle-manifest.json').read_text())
        adapter.verify_bundle(bundle, hashes)

    def test_worker_routes_ensemble_before_tensorflow_import(self):
        import ast
        tree = ast.parse((PIPELINE / 'worker.py').read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'inference')
        route = ast.get_source_segment((PIPELINE / 'worker.py').read_text(), function.body[0])
        self.assertIn("'ensemble-v1'", route)
        self.assertIn('check_cancel', route)
        self.assertIsInstance(function.body[0], ast.If)


if __name__ == '__main__':
    unittest.main()
