#!/bin/sh
# Original Chocolate Doom 3.0.0 + Freedoom 0.13.0 on this lab desktop.
export SDL_RENDER_DRIVER=software
export SDL_VIDEODRIVER=cocoa
exec "$HOME/Applications/Chocolate Doom.app/Contents/MacOS/chocolate-doom" \
  -iwad "$HOME/Games/freedoom-0.13.0/freedoom2.wad" \
  -config "$HOME/Games/ravynos-wasd.cfg" \
  -window -geometry 640x480 -nosound \
  -savedir "$HOME/Games/ravynos-doom-saves" "$@"
