#!/bin/sh
# Fetch the pinned competitor sources and give each its own virtual environment.
#
#   sh benchmarks/competitors/setup.sh [DIR]      # DIR defaults to $FIGURED_COMPETITORS or benchmarks/data/competitors
#
# Each project is downloaded as the GitHub tarball of one pinned commit into DIR/<name>/src. The sources
# are never pip-installed, so no build backend or install hook of theirs runs: run.py puts each source
# tree on sys.path explicitly and starts its adapter with `python -I`. Into each venv go only wheels
# (--only-binary :all:) of the runtime dependencies the project declares, and for Invariant only the
# ones its rule engine imports (it declares pytest, pip, Pillow and others it does not use on that path).
# Read the code before you run it: see the adapters in this directory for the exact entry points used.
set -eu

DIR=${1:-${FIGURED_COMPETITORS:-benchmarks/data/competitors}}
PY=${PYTHON:-python3}
mkdir -p "$DIR"

fetch() {
    name=$1
    repo=$2
    sha=$3
    if [ -f "$DIR/$name/PINNED" ] && [ "$(cat "$DIR/$name/PINNED")" = "$sha" ] && [ -d "$DIR/$name/src" ]; then
        return
    fi
    rm -rf "$DIR/$name/src"
    mkdir -p "$DIR/$name/src"
    curl -fsSL "https://codeload.github.com/$repo/tar.gz/$sha" | tar -xz -C "$DIR/$name/src" --strip-components 1
    echo "$sha" > "$DIR/$name/PINNED"
    echo "$repo" > "$DIR/$name/REPO"
}

venv() {
    name=$1
    shift
    [ -x "$DIR/$name/venv/bin/python" ] || "$PY" -m venv "$DIR/$name/venv"
    if [ $# -gt 0 ]; then
        "$DIR/$name/venv/bin/python" -m pip install -q --disable-pip-version-check --only-binary :all: "$@"
    fi
}

fetch catraca macmaia/catraca 55af0ba5ef4efe973d916ea5f8482443af6c9db8
fetch agentlock webpro255/agentlock 337a9a62aa71fd19197db6c4979b6a04c2f4a0f0
fetch pic-standard pic-standard/pic-standard f9a51969b6db2bd54bfed653e0dd9820a1c9563f
fetch invariant invariantlabs-ai/invariant 2340fe2d9cd619f73d5b67fa05bf8a08c7cad515

venv catraca
venv agentlock "pydantic>=2.0"
venv pic-standard "pydantic>=2.13.5" "jsonschema>=4.0.0"
venv invariant "pydantic>=2.9.2,<3" "lark>=1.1.9" "termcolor>=2.4.0" "rich>=13.5.3" "aiohttp>=3.11.11" \
    "openai>=1.54.4,<2" "regex"

echo "competitors ready in $DIR"
