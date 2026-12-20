#!/usr/bin/env python3
"""Build a diagnostic disk from the pinned uncompressed Armbian ROCK 3A image, without mounts."""
import argparse
import gzip
import hashlib
import os
from pathlib import Path
import shutil
import subprocess as sp
import uuid

SRC = Path(__file__).resolve().parent
VERSION = '6.18.65-current-rockchip64'
BASE_SHA = 'a1918113eb1f1348f9b1b4d32e0871d4fc86db42c987f9361ccc57cb5551c6fe'
MIB = 1 << 20
BOOT_OFFSET, BOOT_LEN, ROOT_OFFSET, DISK_LEN = 16, 256, 272, 3072


def run(*args, data=None):
    p = sp.run(args, input=data, capture_output=True, env={**os.environ, 'LC_ALL':'C'})
    if p.returncode:
        raise RuntimeError(f'{args}: {p.returncode}\n{p.stdout[-800:]!r}\n{p.stderr[-1200:]!r}')
    return p.stdout


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read_ext(root, member, out):
    require(not out.exists(), 'existing output')
    run('debugfs', '-R', f'dump {member} "{out}"', root)
    require(out.is_file() and out.stat().st_size, f'cannot extract {member}')


def newc(files):
    # Only add new files or replace the ORDER file. The original CPIO remains untouched.
    out = bytearray()
    for ino, (name, mode, payload) in enumerate(files+[('TRAILER!!!', 0, b'')], 1):
        n = name.encode('ascii') + b'\0'
        fields = (ino, mode, 0, 0, 1, 0, len(payload), 0, 0, 0, 0, len(n), 0)
        out.extend(b'070701' + b''.join(f'{v:08x}'.encode() for v in fields) + n)
        out.extend(bytes(-len(out) % 4))
        out.extend(payload)
        out.extend(bytes(-len(out) % 4))
    out.extend(bytes(-len(out) % 512))
    return out


def build(source, work):
    require(source.is_file() and sha(source) == BASE_SHA, 'wrong Armbian source image')
    work.mkdir(parents=False, exist_ok=False)
    require(not any(c in str(work) for c in '\n\r"\\'), 'unsupported work path')
    root = work/'root.ext4'
    fat = work/'boot.fat'
    disk = work/'ROCK3A-Debian13-Diag.img'
    boot = work/'fatfiles'
    (boot/'dtb/rockchip').mkdir(parents=True)
    (boot/'LOGS').mkdir()
    # The pinned stock GPT contains a 1807 MiB ext4 starting at 16 MiB.
    run('dd', f'if={source}', f'of={root}', 'bs=1M', 'skip=16', 'count=1807', 'status=none')
    run('e2fsck','-fn',root)
    root_id = str(uuid.uuid4())
    token = uuid.uuid4().hex[:31]+'\n'
    vol = uuid.uuid4().hex[:8].upper()
    boot_id = vol[:4]+'-'+vol[4:]
    (boot/'R3ID.TXT').write_text(token)
    dtb = boot/'dtb/rockchip/rk3568-rock-3a.dtb'
    read_ext(root, f'/boot/dtb-{VERSION}/rockchip/{dtb.name}', dtb)
    read_ext(root, f'/boot/vmlinuz-{VERSION}', boot/'Image')
    read_ext(root, f'/boot/initrd.img-{VERSION}', work/'initrd.gz')
    read_ext(root, f'/boot/config-{VERSION}', work/'kernel.config')
    require(run('fdtget',dtb,'/','compatible').strip() == b'radxa,rock3a rockchip,rk3568','wrong board')
    for node in ('pcie@fe280000','phy@fe8c0000','ethernet@fe010000','vop@fe040000','hdmi@fe0a0000'):
        require(run('fdtget',dtb,'/'+node,'status').strip()==b'okay',node)
    require((boot/'Image').read_bytes()[56:60]==b'ARMd','wrong architecture')
    def rendered(filename):
        return (SRC/filename).read_text().replace('@TOKEN@',token.strip()).replace('@BOOT@',boot_id).replace(
            '@ROOT@',root_id).replace('@SIZE@',f'{dtb.stat().st_size:x}').encode()
    archive = gzip.decompress((work/'initrd.gz').read_bytes())
    listing = run('cpio','-it','--quiet',data=archive).decode().splitlines()
    require('scripts/init-premount/ORDER' not in listing and 'conf/modules' not in listing,'unexpected hooks')
    require(any(x.endswith('/phy-rockchip-snps-pcie3.ko') for x in listing),'missing PCIe PHY')
    bottom = run('cpio','-i','--quiet','--to-stdout','scripts/init-bottom/ORDER',data=archive)
    require(b'/scripts/init-bottom/udev' in bottom, 'wrong initramfs')
    extra = newc([('scripts/init-premount', 0o40755, b''),
                  ('scripts/init-premount/ORDER',0o100644,b'/bin/sh /r3early K1 || :\n'),
                  ('scripts/init-bottom/ORDER',0o100644,b'/bin/sh /r3early K2 || :\n'+bottom),
                  ('r3early',0o100755,rendered('early.sh'))])
    (work/'initrd-diag.gz').write_bytes(gzip.compress(archive+extra, compresslevel=3,mtime=0))
    require((work/'initrd-diag.gz').stat().st_size < 42*MIB,'initrd overlaps QEMU trace buffer')
    run('mkimage','-A','arm64','-O','linux','-T','ramdisk','-C','gzip','-n','uInitrd','-d',work/'initrd-diag.gz',boot/'uInitrd')
    cmd = rendered('boot.cmd').replace(b'@INITLEN@', format((boot/'uInitrd').stat().st_size,'x').encode())
    cmd = cmd.replace(b'@IMGLEN@', format((boot/'Image').stat().st_size,'x').encode())
    (boot/'boot.cmd').write_bytes(cmd)
    run('mkimage','-A','arm','-O','linux','-T','script','-C','none','-d',boot/'boot.cmd',boot/'boot.scr')
    shutil.copyfile(SRC/'INFO.TXT',boot/'INFO.TXT')
    # Keep Armbian's conventional files in FAT root, but use no writable env import.
    (boot/'SHA256.TXT').write_text(''.join(f'{sha(p)}  {p.relative_to(boot)}\n' for p in sorted(boot.rglob('*')) if p.is_file()))
    run('mkfs.fat','-C','-F','32','-i',vol,'-n','ARMBI_BOOT',fat,str(BOOT_LEN*1024))
    run('mcopy','-i',fat,'-s',*sorted(boot.iterdir()),'::/')
    run('fsck.fat','-n',fat)
    # Leave space for backup GPT; no automatic expansion to the rest of the physical SSD.
    new_len = (DISK_LEN-ROOT_OFFSET-1)*MIB
    with root.open('r+b') as f: f.truncate(new_len)
    run('resize2fs',root)
    run('tune2fs','-U',root_id,root)
    (work/'fstab').write_text(f'UUID={root_id} / ext4 defaults,errors=remount-ro 0 1\ntmpfs /tmp tmpfs defaults,nosuid,nodev 0 0\n')
    (work/'record').write_bytes(rendered('record.sh'))
    (work/'noresize').write_text('Diagnostic image: leave the root partition unchanged.\n')
    commands = ['rm /etc/fstab','rm /etc/cron.d/armbian-updates','rm /etc/systemd/system/multi-user.target.wants/ssh.service']
    for name in ('ssh.service','ssh.socket','systemd-networkd-wait-online.service','armbian-resize-filesystem.service','apt-daily.timer','apt-daily-upgrade.timer'):
        commands.append(f'symlink /etc/systemd/system/{name} /dev/null')
    files = [(work/'fstab','/etc/fstab','0644'),(work/'record','/usr/local/sbin/r3-record','0755'),
             (SRC/'record.service','/etc/systemd/system/r3-record.service','0644'),
             (work/'noresize','/root/.no_rootfs_resize','0600')]
    for src,dst,mode in files:
        commands.extend([f'write "{src}" {dst}',f'sif {dst} mode 010{mode}',f'sif {dst} uid 0',f'sif {dst} gid 0'])
    commands.append('symlink /etc/systemd/system/multi-user.target.wants/r3-record.service ../r3-record.service')
    run('debugfs','-w','-f','-',root,data=('\n'.join(commands)+'\n').encode())
    for src,dst,mode in files:
        require(run('debugfs','-R',f'cat {dst}',root)==src.read_bytes(), dst)
        require(('Mode:  '+mode).encode() in run('debugfs','-R',f'stat {dst}',root),mode)
    for c in commands:
        if c.startswith('symlink '):
            _,dst,target=c.split()
            require(('"'+target+'"').encode() in run('debugfs','-R',f'stat {dst}',root),dst)
    run('e2fsck','-fn',root)
    with disk.open('xb') as f: f.truncate(DISK_LEN*MIB)
    table = ('label: gpt\nunit: sectors\n\n'
             'start=32768, size=524288, type=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7, name="armbi_boot", attrs="LegacyBIOSBootable"\n'
             f'start=557056, size={new_len//512}, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name="rootfs"\n')
    run('sfdisk','--wipe','never','--wipe-partitions','never',disk,data=table.encode())
    # Keep the board-specific prepartition data byte-for-byte; never transplant the stock GPT.
    for inp,start,skip,length in [(source,34,34,32768-34),(fat,32768,0,524288),(root,557056,0,new_len//512)]:
        with inp.open('rb') as src, disk.open('r+b') as dst:
            src.seek(skip*512); dst.seek(start*512); remain = length*512
            while remain:
                chunk=src.read(min(remain,4*MIB))
                require(chunk,'short input')
                dst.write(chunk); remain-=len(chunk)
    run('sfdisk','--verify',disk)
    print(run('sfdisk','-d',disk).decode())
    print(f'BOOT={boot_id} root={root_id}\n{sha(disk)}  {disk.name}')


if __name__ == '__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source',type=Path)
    ap.add_argument('new_output_directory',type=Path)
    args=ap.parse_args()
    build(args.source.resolve(),args.new_output_directory.resolve())
