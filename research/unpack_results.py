"""Extract an experiment archive only into a new, isolated run directory."""

import argparse
import zipfile
from pathlib import Path


def unpack(archive_path, destination):
    destination = Path(destination).resolve()
    if destination.exists() and any(destination.iterdir()):
        raise FileExistsError('Use a new run directory')
    with zipfile.ZipFile(archive_path) as archive:
        if sum(member.file_size for member in archive.infolist()) > 512 * 1024 * 1024:
            raise ValueError('Unexpectedly large results archive')
        for member in archive.infolist():
            target = (destination / member.filename).resolve()
            if not target.is_relative_to(destination) or (member.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('Unsafe archive path or symbolic link')
        destination.mkdir(parents=True, exist_ok=True)
        archive.extractall(destination)
    print(destination)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('destination', type=Path)
    arguments = parser.parse_args()
    unpack(arguments.archive, arguments.destination)
