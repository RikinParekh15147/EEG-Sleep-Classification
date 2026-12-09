#!/usr/bin/env bash
set -euo pipefail

cli_env="$HOME/.venvs/colab-cli"
cli_version=0.7.4

# Reuse the same version as the working desktop bridge, without touching login data.
if [[ -x "$cli_env/bin/colab" ]] &&
   "$cli_env/bin/python" -c "import importlib.metadata as m; assert m.version('google-colab-cli') == '$cli_version'" 2>/dev/null &&
   "$cli_env/bin/python" -m pip check &&
   "$cli_env/bin/colab" --help >/dev/null; then
    echo "Colab CLI $cli_version and its dependencies are already ready."
    exit 0
fi

if [[ "$(id -u)" == 0 ]]; then
    elevate=()
else
    elevate=(sudo)
    echo 'Ubuntu may ask for your Linux password to install system packages.'
fi
"${elevate[@]}" apt-get update
"${elevate[@]}" env DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv ca-certificates
mkdir -p "$HOME/.venvs"

if python3 -c 'import sys; assert sys.version_info >= (3, 12)' 2>/dev/null; then
    python3 -m venv "$cli_env"
    "$cli_env/bin/python" -m pip install --upgrade pip
    "$cli_env/bin/python" -m pip install "google-colab-cli==$cli_version"
else
    # Older Ubuntu releases need a newer interpreter for the Colab CLI.
    bootstrap="$HOME/.venvs/sleep-studio-bootstrap"
    python3 -m venv "$bootstrap"
    "$bootstrap/bin/python" -m pip install --upgrade pip uv
    "$bootstrap/bin/uv" python install 3.12
    if [[ ! -x "$cli_env/bin/python" ]] ||
       ! "$cli_env/bin/python" -c 'import sys; assert sys.version_info >= (3, 12)' 2>/dev/null; then
        # Keep any existing environment; replace only the conventional path.
        if [[ -e "$cli_env" ]]; then
            mv "$cli_env" "${cli_env}.backup.$(date +%s).$$"
        fi
        "$bootstrap/bin/uv" venv --python 3.12 "$cli_env"
    fi
    "$bootstrap/bin/uv" pip install --python "$cli_env/bin/python" pip "google-colab-cli==$cli_version"
fi

"$cli_env/bin/python" -m pip check
"$cli_env/bin/colab" --help >/dev/null
echo "Colab CLI $cli_version is ready at $cli_env/bin/colab."
