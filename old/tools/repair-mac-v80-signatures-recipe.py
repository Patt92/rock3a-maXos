from pathlib import Path
import shutil
r=Path("/mnt/build/ravynOS");p=r/"tools/prepare-mac-v80-signatures.py"
s=p.read_text(encoding="utf-8-sig").replace('"MAC_CHECK(socket_check_ioctl, cred, (socket_t)so, cmd, so->so_label);"','"MAC_CHECK(socket_check_ioctl, cred,\\n\\t    (socket_t)so, cmd, so->so_label);"').replace('anchor="int\\tmac_mount_check_fsctl"','anchor="int     mac_mount_check_fsctl"')
p.write_text(s)
backup=r/"build/monterey-mac-v80-signatures-before"
for q in backup.rglob("*"):
 if q.is_file():shutil.copy2(q,r/"src/ravynos/Kernel/xnu"/q.relative_to(backup))
backup.rename(r/"build/monterey-mac-v80-signatures-attempt1-before")
