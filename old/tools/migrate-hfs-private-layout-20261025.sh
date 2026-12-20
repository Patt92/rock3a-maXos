#!/bin/sh
# Single-user migration for the isolated, single-HFS-volume Monterey lab.
# Keep /private canonical and preserve Data/private as a compatibility alias.
set -eu
test "$(/usr/bin/id -u)" = 0
test "$(/usr/bin/uname -s)" = Darwin
if test -d /private && ! test -L /private && test -L /System/Volumes/Data/private; then
    test "$(/usr/bin/readlink /System/Volumes/Data/private)" = ../../../private
    test "$(/usr/bin/stat -f '%d:%i' /private)" = "$(/usr/bin/stat -Lf '%d:%i' /System/Volumes/Data/private)"
    /bin/echo RAVYN_PRIVATE_LAYOUT_ALREADY_CANONICAL
    exit 0
fi
test -L /private
test "$(/usr/bin/readlink /private)" = System/Volumes/Data/private
test -d /System/Volumes/Data/private
test ! -L /System/Volumes/Data/private
test "$(/usr/bin/stat -f '%d' /)" = "$(/usr/bin/stat -f '%d' /System/Volumes/Data/private)"
# Refuse a live graphical/services migration.
if /bin/ps -axo comm | /usr/bin/egrep '/WindowServer$|/loginwindow$|/secd$' >/dev/null; then
    /bin/echo RAVYN_PRIVATE_LAYOUT_REFUSED_LIVE_SERVICES
    exit 1
fi
identity=$(/usr/bin/stat -f '%d:%i:%p:%u:%g' /System/Volumes/Data/private)
flags=$(/usr/bin/stat -f '%Sf' /System/Volumes/Data/private)
/bin/echo "RAVYN_PRIVATE_LAYOUT_BEFORE identity=$identity flags=$flags"
/usr/bin/stat -f '%N %d:%i:%p:%u:%g %Sf' /private /System/Volumes/Data/private
/usr/bin/chflags nosunlnk /System/Volumes/Data/private
# /private was proved to be precisely the staging symlink above.
/bin/rm /private
if ! /bin/mv /System/Volumes/Data/private /private; then
    /bin/ln -s System/Volumes/Data/private /private
    /usr/bin/chflags "$flags" /System/Volumes/Data/private
    exit 1
fi
/bin/ln -s ../../../private /System/Volumes/Data/private
/usr/bin/chflags "$flags" /private
test ! -L /private
test "$(/usr/bin/stat -f '%d:%i:%p:%u:%g' /private)" = "$identity"
test "$(/usr/bin/stat -f '%Sf' /private)" = "$flags"
test "$(/usr/bin/stat -f '%d:%i' /private)" = "$(/usr/bin/stat -Lf '%d:%i' /System/Volumes/Data/private)"
/usr/bin/stat -f '%N %d:%i:%p:%u:%g %Sf' /private /System/Volumes/Data/private
/bin/sync
/bin/echo RAVYN_PRIVATE_LAYOUT_MIGRATION_OK
