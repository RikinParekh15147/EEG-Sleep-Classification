import importlib.util
import unittest

import numpy as np
import pandas as pd

from research.pretrained import predict_recording


@unittest.skipUnless(importlib.util.find_spec('torch'), 'PyTorch is installed in the Colab research runtime')
class NeuralTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec('physioex'), 'Requires the research preprocessing package')
    def test_author_spectrogram_adapter_has_expected_time_frequency_axes(self):
        from research.raw_data import spectrogram_epochs

        signal = np.sin(2 * np.pi * 10 * np.arange(3000) / 100).astype(np.float32)
        values = spectrogram_epochs(np.stack([signal, signal]))
        self.assertEqual(values.shape, (2, 29, 129))
        self.assertTrue(np.isfinite(values).all())
        self.assertLessEqual(abs(int(values[0].mean(axis=0).argmax()) - 26), 1)

    def test_pretrained_voting_keeps_recordings_separate(self):
        import torch
        from torch import nn

        class SequenceEncoder(nn.Module):
            def __init__(self):
                super().__init__()
                self.clf = nn.Module()
                self.clf.clf = nn.Linear(1, 5, bias=False)
                with torch.no_grad():
                    self.clf.clf.weight.copy_(torch.arange(5, dtype=torch.float32)[:, None])

            def encode(self, values):
                encoded = values.mean(dim=(1, 2, 3), keepdim=False)
                return encoded[:, None, None].expand(-1, values.shape[1], 1)

        frame = pd.DataFrame({'subject_id': ['A', 'A', 'B', 'B'], 'epoch_index': [0, 1, 0, 1],
                               'timestamp_seconds': [0, 30, 0, 30]})
        raw = np.array([1, 1, -1, -1], dtype=np.float32)[:, None, None] * np.ones((4, 2, 10), dtype=np.float32)
        provenance = {'name': 'tinysleepnet-supratak', 'config': {'training': {'sequence_length': 20, 'pipeline_preset': 'raw'}}}
        values, embeddings, _ = predict_recording(SequenceEncoder(), provenance, frame, raw, raw, 'cpu')
        np.testing.assert_array_equal(values.argmax(axis=1), [4, 4, 0, 0])
        np.testing.assert_allclose(embeddings[:, 0], [1, 1, -1, -1])

    def test_tcn_predictions_do_not_cross_recording_boundaries(self):
        import torch
        from research.temporal import create_tcn, predict_tcn

        torch.manual_seed(42)
        model = create_tcn(3, hidden=8)
        frame = pd.DataFrame({'subject_id': ['A'] * 10 + ['B'] * 10,
                               'epoch_index': list(range(10)) * 2, 'timestamp_seconds': list(np.arange(10) * 30) * 2})
        first = np.ones((20, 3), dtype=np.float32)
        second = first.copy()
        second[10:] = 1000
        predictions = predict_tcn(model, first, frame, 'cpu')
        changed = predict_tcn(model, second, frame, 'cpu')
        np.testing.assert_allclose(predictions[:10], changed[:10])
        np.testing.assert_allclose(predictions.sum(axis=1), 1)


if __name__ == '__main__':
    unittest.main()
