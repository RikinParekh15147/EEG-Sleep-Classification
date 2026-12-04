"""Bundle source and verified split metadata, excluding data and credentials."""

import base64
import hashlib
import zipfile
from pathlib import Path


root = Path(__file__).resolve().parents[1]
target = root / 'research/source.zip'
with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
    for path in sorted((root / 'research').rglob('*.py')):
        if path.name in {'remote_payload.py', 'remote_sync.py'} or any(part in {'.venv', '__pycache__', 'runs', 'cache'} for part in path.parts):
            continue
        archive.write(path, str(path.relative_to(root)))
    archive.write(root / 'refinement_artifacts/verified/split_summary.json', 'refinement_artifacts/verified/split_summary.json')
    archive.write(root / 'refinement_artifacts/verified/refinement_model.json', 'refinement_artifacts/verified/refinement_model.json')
payload = base64.b64encode(target.read_bytes()).decode('ascii')
digest = hashlib.sha256(target.read_bytes()).hexdigest()
bootstrap = (
    'import base64, hashlib, runpy, zipfile\nfrom pathlib import Path\n'
    f'payload = base64.b64decode({payload!r})\n'
    f'assert hashlib.sha256(payload).hexdigest() == {digest!r}\n'
    "archive_path = Path('/content/eeg_ensemble_source.zip')\narchive_path.write_bytes(payload)\n"
    "source = Path('/content/eeg_pretrained_source')\nsource.mkdir(exist_ok=True)\n"
    "with zipfile.ZipFile(archive_path) as archive:\n"
    "    for member in archive.infolist():\n"
    "        if not (source / member.filename).resolve().is_relative_to(source.resolve()):\n"
    "            raise ValueError('Unsafe source archive')\n"
    "    archive.extractall(source)\n"
    "_launch_result = runpy.run_path(str(source / 'research/launch_remote.py'), run_name='__main__')\n"
)
(root / 'research/remote_payload.py').write_text(bootstrap, encoding='utf-8')
sync = bootstrap[:bootstrap.index('_launch_result = ')] + "print('Research source synchronized; no worker launched.')\n"
(root / 'research/remote_sync.py').write_text(sync, encoding='utf-8')
print(target)
