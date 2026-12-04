import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from research.common import (
    FEATURES, PROBABILITIES, choose_ensemble, compose, contextualize, evaluate,
    architecture, fit_temperature, fuse, load_tables, measurement_errors, paired_recording_bootstrap, probabilities, segments, temperature_scale,
)
from research.pretrained import window_indices
from research.raw_data import annotation_epochs, create_cohort, discover_recordings, validate_edf_size


class ProtocolTests(unittest.TestCase):
    def frame(self):
        return pd.DataFrame({'subject_id': ['A', 'A', 'A', 'B', 'B'],
                             'epoch_index': [0, 1, 3, 0, 1],
                             'timestamp_seconds': [0, 30, 90, 0, 30],
                             'true_label': [0, 1, 2, 3, 4]})

    def test_context_never_crosses_recordings_or_gaps(self):
        frame = self.frame()
        values = np.arange(5, dtype=np.float32)[:, None]
        np.testing.assert_array_equal(contextualize(values, frame, 1),
                                      [[0, 0, 1], [0, 1, 1], [2, 2, 2], [3, 3, 4], [3, 4, 4]])
        self.assertEqual(segments(frame), [(0, 2), (2, 3), (3, 5)])

    def test_hierarchy_preserves_probability_mass(self):
        result = compose([[0.2, 0.3, 0.5]], [[0.1, 0.6, 0.3]])
        np.testing.assert_allclose(result, [[0.2, 0.05, 0.3, 0.15, 0.3]])
        np.testing.assert_allclose(result.sum(axis=1), 1)

    def test_invalid_probabilities_and_weights_are_rejected(self):
        for values in [[[1, 0, 0, 0, np.nan]], [[1, -1, 0, 0, 1]], [[0, 0, 0, 0, 0]]]:
            with self.assertRaises(ValueError):
                probabilities(values)
        with self.assertRaises(ValueError):
            fuse([np.eye(5)], [-1])
        with self.assertRaises(ValueError):
            fuse([np.eye(5), np.eye(5)[:2]], [0.5, 0.5])

    def test_temperature_preserves_predictions_and_normalization(self):
        values = 0.9 * np.eye(5) + 0.02
        scaled = temperature_scale(values, 2)
        np.testing.assert_array_equal(scaled.argmax(axis=1), values.argmax(axis=1))
        np.testing.assert_allclose(scaled.sum(axis=1), 1)
        temperature = fit_temperature(values, np.arange(5))
        self.assertGreater(temperature, 0)

    def test_ensemble_selects_from_development_predictions(self):
        truth = np.arange(5)
        good = 0.9 * np.eye(5) + 0.02
        bad = np.roll(good, 1, axis=1)
        chosen = choose_ensemble({'good': good, 'bad': bad}, truth)
        self.assertEqual(chosen['weights'][chosen['names'].index('good')], 1)
        self.assertAlmostEqual(chosen['selection_macro_f1'], 1)

    def test_sequence_windows_cover_edges_without_missing_epochs(self):
        for count in [1, 7, 20, 21, 49, 100]:
            windows = window_indices(count, 20, 10)
            self.assertEqual(set(np.concatenate(windows)), set(range(count)))
            self.assertTrue(all(len(window) == 20 for window in windows))
        with self.assertRaises(ValueError):
            window_indices(10, 20, 21)

    def test_annotation_alignment_preserves_gaps_and_skips_unknown(self):
        times, labels = annotation_epochs([0, 60, 90, 120], [60, 30, 30, 30],
                                          ['Sleep stage N2', 'Sleep stage ?', 'Sleep stage R', 'Sleep stage N3'], 140)
        np.testing.assert_array_equal(times, [0, 30, 90])
        np.testing.assert_array_equal(labels, [2, 2, 4])
        with self.assertRaises(ValueError):
            annotation_epochs([0, 0], [30, 30], ['Sleep stage N1', 'Sleep stage N2'], 60)

    def test_new_cohort_is_reserved_before_any_label_read(self):
        summary = {'split_subject_ids': {'train': ['A'], 'val': ['B'], 'test': ['C']}}
        paths = dict.fromkeys(['A', 'B', 'C', 'D', 'E', 'F'], None)
        with tempfile.TemporaryDirectory() as directory:
            cohort = create_cohort(paths, summary, Path(directory) / 'cohort.json', locked_count=2)
        self.assertEqual(len(cohort['locked_test']), 2)
        self.assertFalse(set(cohort['locked_test']) & {'A', 'B', 'C'})
        self.assertFalse(set(cohort['locked_test']) & set(cohort['unused_recordings']))

    def test_duplicate_edfs_must_be_byte_identical(self):
        header = bytearray(b' ' * 512)
        for start, value in [(0, b'0       '), (184, b'512     '), (236, b'1       '),
                              (244, b'30      '), (252, b'1   '), (472, b'8       ')]:
            header[start:start + len(value)] = value
        original = header + b'original-signal'.ljust(16, b' ')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'recordings').mkdir()
            (root / 'A.edf').write_bytes(original)
            (root / 'recordings/A.edf').write_bytes(original)
            (root / 'A_sleepscoring.edf').write_bytes(header + b'annotations'.ljust(16, b' '))
            self.assertEqual(set(discover_recordings(root)), {'A'})
            (root / 'recordings/A.edf').write_bytes(original[:520])
            self.assertEqual(set(discover_recordings(root)), {'A'})
            with self.assertRaisesRegex(ValueError, 'size'):
                validate_edf_size(root / 'recordings/A.edf')
            (root / 'recordings/A.edf').write_bytes(header + b'conflict-signal'.ljust(16, b' '))
            with self.assertRaisesRegex(ValueError, 'Conflicting'):
                discover_recordings(root)

    def test_load_tables_rejects_recording_leakage(self):
        with tempfile.TemporaryDirectory() as directory:
            frame = self.frame().iloc[:2].copy()
            frame[FEATURES] = 0.1
            frame[PROBABILITIES] = 0.2
            for split in ['train', 'val', 'test']:
                frame.to_csv(Path(directory) / f'{split}_epoch_predictions.csv', index=False)
            with self.assertRaisesRegex(ValueError, 'overlap'):
                load_tables(directory)

    def test_evaluation_uses_all_five_stage_columns(self):
        frame = self.frame()
        scores = evaluate(frame, np.eye(5))
        self.assertEqual(scores['accuracy'], 1)
        self.assertEqual(scores['macro_f1'], 1)
        self.assertEqual(scores['ece'], 0)
        self.assertEqual(scores['recordings'], 2)

    def test_sleep_measurements_disable_timing_across_gaps(self):
        result = architecture([0, 1, 2, 4, 0], [0, 30, 60, 90, 120])
        self.assertEqual(result['TST_minutes'], 1.5)
        self.assertEqual(result['WASO_minutes'], 0.5)
        self.assertAlmostEqual(result['N2_percent'], 100 / 3)
        self.assertEqual(result['REM_latency_min'], 1)
        gap = architecture([0, 1, 2, 4, 0], [0, 30, 90, 120, 150])
        self.assertIsNone(gap['WASO_minutes'])
        self.assertIsNone(gap['fragmentation_index'])

    def test_perfect_predictions_have_zero_measurement_error(self):
        scores = measurement_errors(self.frame(), np.eye(5))
        for item in scores['mean_absolute_errors'].values():
            if item['mae'] is not None:
                self.assertEqual(item['mae'], 0)

    def test_bootstrap_resamples_recordings_and_compares_paired_predictions(self):
        scores = paired_recording_bootstrap(self.frame(), np.eye(5), np.eye(5), samples=20)
        self.assertEqual(scores['resampling_unit'], 'recording')
        self.assertEqual(scores['accuracy_difference_95pct'], [0, 0])
        self.assertEqual(scores['macro_f1_difference_95pct'], [0, 0])

    def test_saved_oof_folds_are_disjoint(self):
        path = Path(__file__).resolve().parents[1] / 'runs/spectral-v1/folds.json'
        if not path.exists():
            self.skipTest('Initial experiment has not been run')
        for fold in json.loads(path.read_text()):
            self.assertFalse(set(fold['training_ids']) & set(fold['held_out_ids']))


if __name__ == '__main__':
    unittest.main()
