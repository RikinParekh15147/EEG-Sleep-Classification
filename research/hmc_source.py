"""Cache the exact public HMC v1.1 files with publisher checksum validation."""

import re
import urllib.error
import urllib.request
from pathlib import Path

from research.common import sha256
from research.raw_data import validate_edf_size


SOURCES = ['https://physionet-open.s3.amazonaws.com/hmc-sleep-staging/1.1/',
           'https://physionet.org/files/hmc-sleep-staging/1.1/']


class OfficialHMC:
    def __init__(self, cache=Path('/content/eeg_verified_hmc')):
        self.cache = Path(cache)
        self.cache.mkdir(parents=True, exist_ok=True)
        manifest = self.cache / 'SHA256SUMS.txt'
        if not manifest.exists():
            error = None
            for origin in SOURCES:
                try:
                    with urllib.request.urlopen(origin + 'SHA256SUMS.txt', timeout=60) as response:
                        content = response.read()
                    manifest.write_bytes(content)
                    error = None
                    break
                except (OSError, urllib.error.URLError) as caught:
                    error = caught
            if error is not None:
                raise RuntimeError('Cannot read the publisher checksum manifest') from error
        self.checksums = {}
        for line in manifest.read_text().splitlines():
            digest, name = line.split(maxsplit=1)
            if re.fullmatch(r'[a-f0-9]{64}', digest) and re.fullmatch(r'recordings/SN\d{3}(?:_sleepscoring)?\.edf', name):
                self.checksums[Path(name).name] = digest
        if len(self.checksums) < 100:
            raise ValueError('The publisher manifest is incomplete or malformed')
        self.manifest_sha256 = sha256(manifest)

    def recordings(self):
        return {Path(name).stem: (self.cache / name, self.cache / (Path(name).stem + '_sleepscoring.edf'))
                for name in sorted(self.checksums) if not name.endswith('_sleepscoring.edf') and
                Path(name).stem + '_sleepscoring.edf' in self.checksums}

    def materialize(self, name):
        if name not in self.checksums:
            raise ValueError('File is not in the pinned HMC release')
        destination = self.cache / name
        expected = self.checksums[name]
        if destination.is_file() and sha256(destination) == expected:
            validate_edf_size(destination)
            return destination
        temporary = destination.with_suffix('.edf.part')
        last_error = None
        for origin in SOURCES:
            for attempt in range(2):
                try:
                    with urllib.request.urlopen(origin + 'recordings/' + name, timeout=90) as response, temporary.open('wb') as handle:
                        while chunk := response.read(1024 * 1024):
                            handle.write(chunk)
                    if sha256(temporary) != expected:
                        raise ValueError('Downloaded EDF does not match the publisher checksum')
                    validate_edf_size(temporary)
                    temporary.replace(destination)
                    print(f'VERIFIED_INPUT {name} bytes={destination.stat().st_size}', flush=True)
                    return destination
                except (OSError, ValueError, urllib.error.URLError) as error:
                    last_error = error
                    print(f'INPUT_RETRY {name} attempt={attempt + 1} error={type(error).__name__}', flush=True)
        raise RuntimeError(f'Unable to retrieve verified input {name}') from last_error

    def materialize_pair(self, recording):
        return self.materialize(recording + '.edf'), self.materialize(recording + '_sleepscoring.edf')
