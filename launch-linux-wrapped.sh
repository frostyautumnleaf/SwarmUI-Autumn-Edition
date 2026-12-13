#!/usr/bin/env bash
# Runs launch-linux.sh inside a bubblewrap sandbox (https://github.com/containers/bubblewrap) with no network and GPU access.
#
# The sandbox has its own network namespace holding only a private loopback: nothing inside can reach the internet or your LAN.
# So that you can still open the web interface, a one-way bridge forwards http://127.0.0.1:7801 on this computer into the sandbox
# through a unix socket. Connections can only be opened from outside to inside, never the other way.
#
# Your home folder is hidden, and the system is read-only. Only this folder is writable (except .git, the launch scripts, and launchtools).
#
# Anything needing the internet does not work in here: updates, model downloads, and installing extensions or features.
# Run ./launch-linux.sh (unsandboxed) for those, and once after a 'git pull' if the build needs new NuGet packages.
#
# Settings (environment variables):
#   SWARM_PORT          Port for the web interface (default 7801).
#   SWARM_SANDBOX_RO    Extra folders to expose read-only, separated by ':' (eg where your models are, if outside this folder).
#   SWARM_SANDBOX_RW    Extra folders to expose writable, separated by ':'.
#
# Options:
#   --openh3model <file.gguf>   Model for OpenH3 IR's built-in CPU server, used when 'OpenH3 IR Model Path' is left empty.
#                               Its folder is exposed read-only, so an mmproj file beside it is found too.
# All other arguments are passed on to SwarmUI.
#
# './launch-linux-wrapped.sh --sandbox-exec <command>' runs a command inside the sandbox instead, to check what it can see.

set -euo pipefail

SCRIPT_DIR=$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" &> /dev/null && pwd -P )
PORT="${SWARM_PORT:-7801}"

OPENH3_MODEL=""
passthrough=()
while [ $# -gt 0 ]; do
    case "$1" in
        --openh3model)
            if [ $# -lt 2 ]; then
                echo "--openh3model needs the path of a .gguf model file." >&2
                exit 1
            fi
            OPENH3_MODEL="$2"
            shift 2
            ;;
        --openh3model=*)
            OPENH3_MODEL="${1#*=}"
            shift
            ;;
        --sandbox-exec)
            # Everything after this is the command to run, so stop reading options.
            passthrough+=("$@")
            break
            ;;
        *)
            passthrough+=("$1")
            shift
            ;;
    esac
done
set -- ${passthrough[@]+"${passthrough[@]}"}

if [ -n "$OPENH3_MODEL" ]; then
    if [[ "$OPENH3_MODEL" != *.gguf ]] || [ ! -f "$OPENH3_MODEL" ]; then
        echo "--openh3model must be an existing .gguf file, got '$OPENH3_MODEL'." >&2
        exit 1
    fi
    # Absolute, because SwarmUI runs from its own folder.
    OPENH3_MODEL="$(cd -- "$(dirname -- "$OPENH3_MODEL")" && pwd -P)/$(basename -- "$OPENH3_MODEL")"
fi

for tool in bwrap socat; do
    if ! command -v "$tool" > /dev/null; then
        echo "Please install '$tool' first (packages 'bubblewrap' and 'socat')." >&2
        exit 1
    fi
done

BRIDGE_DIR=$(mktemp -d "${XDG_RUNTIME_DIR:-/tmp}/swarm-sandbox.XXXXXX")
BRIDGE_PID=""
cleanup() {
    if [ -n "$BRIDGE_PID" ]; then
        kill "$BRIDGE_PID" 2> /dev/null || true
    fi
    # Only the socket and the then-empty folder, never a recursive delete.
    rm -f -- "$BRIDGE_DIR/ui.sock"
    rmdir -- "$BRIDGE_DIR" 2> /dev/null || true
}
trap cleanup EXIT

args=(
    # Every namespace is separate, including the network.
    --unshare-all
    --die-with-parent
    --ro-bind /usr /usr
    --ro-bind /etc /etc
    --ro-bind /sys /sys
    --proc /proc
    --dev /dev
    --tmpfs /tmp
    --tmpfs "$HOME"
    --bind "$BRIDGE_DIR" /run/swarm-bridge
)

# /bin, /lib and friends are usually links into /usr, but some systems have real folders.
for dir in /bin /sbin /lib /lib64; do
    if [ -L "$dir" ]; then
        args+=(--symlink "$(readlink "$dir")" "$dir")
    elif [ -d "$dir" ]; then
        args+=(--ro-bind "$dir" "$dir")
    fi
done
if [ -d /opt ]; then
    args+=(--ro-bind /opt /opt)
fi

# GPU access: NVIDIA devices, and DRI/KFD for AMD and Intel.
for dev in /dev/nvidia* /dev/dri /dev/kfd; do
    if [ -e "$dev" ]; then
        args+=(--dev-bind "$dev" "$dev")
    fi
done

# The .NET SDK and the already-downloaded NuGet packages, so that rebuilding works offline.
for dir in "$HOME/.dotnet" "$HOME/.nuget"; do
    if [ -d "$dir" ]; then
        args+=(--ro-bind "$dir" "$dir")
    fi
done

args+=(--bind "$SCRIPT_DIR" "$SCRIPT_DIR")
# Keep sandboxed code from changing things that run outside the sandbox later.
for path in .git launchtools launch-linux.sh launch-linux-wrapped.sh launch-linux-dev.sh; do
    if [ -e "$SCRIPT_DIR/$path" ]; then
        args+=(--ro-bind "$SCRIPT_DIR/$path" "$SCRIPT_DIR/$path")
    fi
done

IFS=':' read -r -a extra_ro <<< "${SWARM_SANDBOX_RO:-}"
for dir in "${extra_ro[@]}"; do
    if [ -n "$dir" ]; then
        args+=(--ro-bind "$dir" "$dir")
    fi
done
IFS=':' read -r -a extra_rw <<< "${SWARM_SANDBOX_RW:-}"
for dir in "${extra_rw[@]}"; do
    if [ -n "$dir" ]; then
        args+=(--bind "$dir" "$dir")
    fi
done

if [ -n "$OPENH3_MODEL" ]; then
    # The folder of the file, and of what it points to if it is a link. Folders inside SwarmUI's are already there.
    for dir in "$(dirname -- "$OPENH3_MODEL")" "$(dirname -- "$(readlink -f -- "$OPENH3_MODEL")")"; do
        if [[ "$dir/" != "$SCRIPT_DIR/"* ]]; then
            args+=(--ro-bind "$dir" "$dir")
        fi
    done
fi

# Start from an empty environment, so tokens and keys in yours are not passed in.
args+=(
    --clearenv
    --setenv HOME "$HOME"
    --setenv PATH "/usr/local/bin:/usr/bin:/bin"
    --setenv LANG "${LANG:-C.UTF-8}"
    --setenv TERM "${TERM:-xterm}"
    --setenv SWARM_PORT "$PORT"
)
for var in CUDA_VISIBLE_DEVICES HIP_VISIBLE_DEVICES DOTNET_ROOT; do
    if [ -n "${!var:-}" ]; then
        args+=(--setenv "$var" "${!var}")
    fi
done
if [ -n "$OPENH3_MODEL" ]; then
    args+=(--setenv SWARM_OPENH3_MODEL "$OPENH3_MODEL")
fi
args+=(--chdir "$SCRIPT_DIR")

if [ "${1:-}" == "--sandbox-exec" ]; then
    shift
    inner=("$@")
    bridge=""
else
    # Inside: pass bridge connections on to the server, then start it as usual.
    inner=(bash -c 'socat UNIX-LISTEN:/run/swarm-bridge/ui.sock,fork "TCP:127.0.0.1:$SWARM_PORT" &
exec ./launch-linux.sh --launch_mode none --host 127.0.0.1 --port "$SWARM_PORT" "$@"' swarm "$@")
    bridge="yes"
fi

if [ -n "$bridge" ]; then
    socat "TCP-LISTEN:$PORT,bind=127.0.0.1,fork,reuseaddr" "UNIX-CONNECT:$BRIDGE_DIR/ui.sock" 2> /dev/null &
    BRIDGE_PID=$!
    sleep 0.2
    if ! kill -0 "$BRIDGE_PID" 2> /dev/null; then
        echo "Port $PORT is already in use. Stop the other program, or set SWARM_PORT." >&2
        exit 1
    fi
    echo "Sandboxed SwarmUI (no network): open http://127.0.0.1:$PORT once it has started."
fi

bwrap "${args[@]}" "${inner[@]}"
