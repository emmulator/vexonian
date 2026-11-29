#!/bin/bash
# Run Bosconian (bosco1) in the MAME flatpak with this repo's prototype plugins.
# Usage: prototype/run-mame.sh PLUGIN [extra MAME args...]
#   e.g. prototype/run-mame.sh vexprobe -video none -sound none -nothrottle -seconds_to_run 40
# The plugin path must keep MAME's own folder first: its boot.lua is what loads plugins.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
PLUGIN="$1"; shift
ROMPATH="${ROMPATH:-$HOME/ROMs/mame}"
mkdir -p "$HERE/out"
# flatpak does not pass the environment through: forward the plugins' settings explicitly
ENVS=(--env=VEXPROBE_OUT="${VEXPROBE_OUT:-$HERE/out/vexprobe.txt}")
for v in VEXDUMP_DIR VEXDUMP_START VEXDUMP_END VEXDUMP_EVERY VEXPLAY_SCRIPT VEXSOUND_OUT VEXSOUND_SOLO VEXIO_DIR; do
  [ -n "${!v:-}" ] && ENVS+=(--env="$v=${!v}")
done
SNAP=()
if [ -n "${VEXDUMP_DIR:-}" ]; then
  mkdir -p "$VEXDUMP_DIR"
  SNAP=(-snapshot_directory "$VEXDUMP_DIR" -snapname "snap/%i")   # snapshots land in $VEXDUMP_DIR/snap/0000.png, 0001.png, ...
fi
# -nothrottle with sound on blasts the game at 20x speed through the speakers: default to -sound none
# (-wavwrite still records). Pass your own -sound to override.
case " $* " in *" -nothrottle "*) case " $* " in *" -sound "*) ;; *) set -- "$@" -sound none ;; esac ;; esac
# XWayland: on KDE Wayland the input method swallows MAME's character keys (5 = coin, 1 = start)
exec flatpak run --nosocket=wayland --socket=x11 --env=SDL_VIDEODRIVER=x11 "${ENVS[@]}" org.mamedev.MAME bosco1 \
  -rompath "$ROMPATH" -pluginspath "/app/share/mame/plugins;$HERE/mame-plugins" \
  -plugin "$PLUGIN" -skip_gameinfo "${SNAP[@]}" "$@"
