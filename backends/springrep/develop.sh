#!/usr/bin/env bash
# Build the experimental springrep backend and place it next to solidfunc's own extension, so
# that SOLIDFUNC_KERNEL=springrep selects it:
#
#   backends/springrep/develop.sh
#   SOLIDFUNC_KERNEL=springrep uv run --no-sync pytest
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
export PYO3_PYTHON="${PYO3_PYTHON:-$root/.venv/bin/python}"

# Build from the backend's own directory: its rust-toolchain.toml pins the newer compiler.
(cd "$here" && cargo build --release --locked)

case "$(uname -s)" in
    Darwin) built="$here/target/release/lib_core_springrep.dylib" ;;
    *) built="$here/target/release/lib_core_springrep.so" ;;
esac
# The installed package, editable or not, is where `import solidfunc` looks.
package="$("$PYO3_PYTHON" -c 'import pathlib, solidfunc; print(pathlib.Path(solidfunc.__file__).parent)')"
cp "$built" "$package/_core_springrep.abi3.so"
echo "installed $package/_core_springrep.abi3.so"
