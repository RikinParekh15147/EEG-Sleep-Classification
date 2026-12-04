import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from research.hmc_source import OfficialHMC


class SourceTests(unittest.TestCase):
    def fixture(self, root):
        header = bytearray(b' ' * 512)
        for start, value in [(0, b'0       '), (184, b'512     '), (236, b'1       '),
                              (244, b'30      '), (252, b'1   '), (472, b'8       ')]:
            header[start:start + len(value)] = value
        content = bytes(header) + b'valid-signal'.ljust(16, b' ')
        digest = hashlib.sha256(content).hexdigest()
        entries = [f'{digest} recordings/SN{index:03d}{suffix}.edf' for index in range(1, 61)
                   for suffix in ['', '_sleepscoring']]
        (root / 'SHA256SUMS.txt').write_text('\n'.join(entries))
        return content

    def test_verified_cache_never_needs_a_network_request(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            content = self.fixture(root)
            target = root / 'SN001.edf'
            target.write_bytes(content)
            source = OfficialHMC(root)
            with patch('urllib.request.urlopen') as request:
                self.assertEqual(source.materialize('SN001.edf'), target)
                request.assert_not_called()
            self.assertEqual(len(source.recordings()), 60)

    def test_corrupt_cache_is_replaced_only_by_verified_content(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            content = self.fixture(root)
            target = root / 'SN001.edf'
            target.write_bytes(b'truncated')
            source = OfficialHMC(root)
            with patch('urllib.request.urlopen', return_value=io.BytesIO(content)):
                source.materialize('SN001.edf')
            self.assertEqual(target.read_bytes(), content)
            with self.assertRaisesRegex(ValueError, 'pinned'):
                source.materialize('../other.edf')


if __name__ == '__main__':
    unittest.main()
