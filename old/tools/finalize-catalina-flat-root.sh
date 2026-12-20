#!/bin/sh
# Flat HFS compatibility layout, after successful native archive extraction.
set -eu
target=${1:?Expected disposable target volume}
[ "$target" = /Volumes/RavynCatalina ] || exit 2
[ "$(cat /tmp/catalina-core-extract.status)" = 0 ] || exit 1
/sbin/mount | /usr/bin/grep -F ' on /Volumes/RavynCatalina ' >/dev/null || exit 1
[ -x "$target/sbin/launchd" ]
[ -x "$target/System/Library/CoreServices/Finder.app/Contents/MacOS/Finder" ]
[ -d "$target/System/Library/Templates/Data/private/etc" ]
/usr/bin/ditto --rsrc --extattr --acl "$target/System/Library/Templates/Data" "$target"
view="$target/System/Volumes/Data"
/bin/mkdir -p "$view"
data_alias() {
    relative=$1
    link=$2
    parent=$3
    /bin/mkdir -p "$target/$relative" "$view/$parent"
    if [ -L "$view/$relative" ]; then
        [ "$(/usr/bin/readlink "$view/$relative")" = "$link" ] || exit 1
    elif [ -e "$view/$relative" ]; then
        /bin/rmdir "$view/$relative"
        /bin/ln -s "$link" "$view/$relative"
    else
        /bin/ln -s "$link" "$view/$relative"
    fi
}
data_alias 'AppleInternal' '../../../AppleInternal' '.'
data_alias 'Applications' '../../../Applications' '.'
data_alias 'Library' '../../../Library' '.'
data_alias 'System/Library/Caches' '../../../../Library/Caches' 'System/Library'
data_alias 'System/Library/Assets' '../../../../Library/Assets' 'System/Library'
data_alias 'System/Library/PreinstalledAssets' '../../../../Library/PreinstalledAssets' 'System/Library'
data_alias 'System/Library/AssetsV2' '../../../../Library/AssetsV2' 'System/Library'
data_alias 'System/Library/PreinstalledAssetsV2' '../../../../Library/PreinstalledAssetsV2' 'System/Library'
data_alias 'System/Library/CoreServices/CoreTypes.bundle/Contents/Library' '../../../../../../../Library/CoreServices/CoreTypes.bundle/Contents/Library' 'System/Library/CoreServices/CoreTypes.bundle/Contents'
data_alias 'System/Library/Speech' '../../../../Library/Speech' 'System/Library'
data_alias 'Users' '../../../Users' '.'
data_alias 'Volumes' '../../../Volumes' '.'
data_alias 'cores' '../../../cores' '.'
data_alias 'opt' '../../../opt' '.'
data_alias 'private' '../../../private' '.'
data_alias 'usr/local' '../../../../usr/local' 'usr'
data_alias 'usr/libexec/cups' '../../../../../usr/libexec/cups' 'usr/libexec'
data_alias 'usr/share/snmp' '../../../../../usr/share/snmp' 'usr/share'
/bin/cp -p /System/Library/LaunchDaemons/org.ravynos.lab.serial-shell.plist "$target/System/Library/LaunchDaemons/"
/bin/chmod 644 "$target/System/Library/LaunchDaemons/org.ravynos.lab.serial-shell.plist"
/usr/bin/plutil -lint "$target/System/Library/LaunchDaemons/org.ravynos.lab.serial-shell.plist"
/bin/ls -ld "$target/private/tmp" "$target/private/var/tmp" "$target/private/var/db/dslocal/nodes/Default/users/root.plist"
/bin/ls -l "$target/etc" "$target/var" "$target/tmp"
/bin/echo Flat-HFS-layout-prepared
/bin/sync
