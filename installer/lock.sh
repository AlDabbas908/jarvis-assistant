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

# catap hears the Mac's own sound and is only made for macOS 14.2 and later, so uv leaves it out above. Added by hand, with the
# marker that has an older Mac pass over it. What it needs itself is in the lists already.
grep '^catap==' ../requirements.txt | sed 's/;.*//' > "$extra/catap.in"
older="$(grep '^catap==' ../requirements.txt | grep -o 'platform_release not in "[^"]*"')"
MACOSX_DEPLOYMENT_TARGET=14.2 lock aarch64-apple-darwin "$extra/catap.txt" --no-deps --no-header "$extra/catap.in"
for file in mac.txt mac-intel.txt; do
  sed "s/^\\(catap==[^ ]*\\)/\\1 ; $older/" "$extra/catap.txt" >> "$file"
done
