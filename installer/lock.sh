#!/bin/bash
# Works out the exact packages for each kind of computer, with their hashes. Run it after changing requirements.txt, on any
# computer with uv (https://docs.astral.sh/uv/), then commit what it changes. The installer and his updates install only these.
set -euo pipefail
cd "$(dirname "$0")"
extra="$(mktemp -d)"
trap 'rm -rf "$extra"' EXIT
lock() {  # platform, file, then more arguments
  local platform=$1 file=$2; shift 2
  uv pip compile --quiet --python-platform "$platform" --python-version 3.12 --only-binary :all: --generate-hashes --no-annotate --no-config \
    --custom-compile-command "installer/lock.sh" --output-file "$file" "$@"
}
# Windows needs Microsoft's C++ files, which not every PC has. With this package nobody has to install them as administrator.
echo "msvc-runtime" > "$extra/windows.in"
printf 'onnxruntime-gpu[cuda,cudnn]==1.26.0\nnvidia-cublas-cu12\nmsvc-runtime\n' > "$extra/nvidia.in"
echo "onnxruntime ; sys_platform == 'never'" > "$extra/no-cpu.txt"  # the graphics card's version takes its place

lock x86_64-pc-windows-msvc windows.txt ../requirements.txt "$extra/windows.in"
lock x86_64-pc-windows-msvc windows-nvidia.txt ../requirements.txt "$extra/nvidia.in" --override "$extra/no-cpu.txt"
lock aarch64-apple-darwin mac.txt ../requirements.txt
lock x86_64-apple-darwin mac-intel.txt ../requirements.txt
