"""Attach to one existing Colab runtime without allocating another VM."""

from pathlib import Path

from colab_cli.common import state
from colab_cli.state import SessionState


state.config_path = str(Path.home() / '.local/share/eeg-sleep-studio/sessions.json')
_, assignments = state.sync_sessions()
if len(assignments) != 1:
    raise RuntimeError(f'Expected one user-connected runtime; found {len(assignments)}')
assignment = assignments[0]
proxy = assignment.runtime_proxy_info
existing = state.store.get('eeg-pretrained-ensemble')
if existing is not None and existing.endpoint == assignment.endpoint:
    existing.token = proxy.token
    existing.url = proxy.url
    existing.token_expires_at = proxy.expires_at()
    state.store.add(existing)
else:
    state.store.add(SessionState(
        name='eeg-pretrained-ensemble', token=proxy.token, url=proxy.url,
        endpoint=assignment.endpoint, token_expires_at=proxy.expires_at(),
        accelerator=assignment.accelerator, variant='DEFAULT',
    ))
print('Attached eeg-pretrained-ensemble to the user-connected runtime.')
