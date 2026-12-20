#!/bin/sh
# Native single-user HFS layout migration. Rename on one device; never copy or
# recreate keychain contents. Preserve the original symlink and identity proof.
set -eu
[ "$(id -u)" = 0 ]
boot_args=$(sysctl -n kern.bootargs)
case " $boot_args " in
  *" -s "*) ;;
  *) echo 'Refusing layout migration without single-user boot argument' >&2; exit 1 ;;
esac
[ -L /Library ]
[ -d /System/Volumes/Data/Library ]
[ ! -L /System/Volumes/Data/Library ]
[ "$(stat -f %d /)" = "$(stat -f %d /System/Volumes/Data/Library)" ]
case "$(readlink /Library)" in
  System/Volumes/Data/Library|/System/Volumes/Data/Library) ;;
  *) echo 'Unexpected /Library target' >&2; exit 1 ;;
esac
proof=/cores/library-canonical-layout-20261026-az
[ ! -e "$proof" ]
mkdir -m 700 "$proof"
stat -f '%d:%i' /System/Volumes/Data/Library > "$proof/directory.before"
stat -f '%d:%i' /Library/Keychains/System.keychain /var/db/SystemKey > "$proof/identity.before"
shasum -a 256 /Library/Keychains/System.keychain /var/db/SystemKey > "$proof/content.before"
mv /Library "$proof/Library.original-symlink"
if ! mv /System/Volumes/Data/Library /Library; then
    mv "$proof/Library.original-symlink" /Library
    echo 'Directory rename failed; restored original alias' >&2
    exit 1
fi
ln -s /Library /System/Volumes/Data/Library
stat -f '%d:%i' /Library > "$proof/directory.after"
stat -f '%d:%i' /Library/Keychains/System.keychain /var/db/SystemKey > "$proof/identity.after"
shasum -a 256 /Library/Keychains/System.keychain /var/db/SystemKey > "$proof/content.after"
cmp "$proof/directory.before" "$proof/directory.after"
cmp "$proof/identity.before" "$proof/identity.after"
cmp "$proof/content.before" "$proof/content.after"
[ ! -L /Library ]
[ -L /System/Volumes/Data/Library ]
/cores/kpay/probe
sync
echo 'LIBRARY_LAYOUT_IDENTITY_AND_CONTENT_PRESERVED'
