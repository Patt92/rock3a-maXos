#!/usr/bin/env python3
"""Record bounded native link-xattr/prefix tests separately from full-root acceptance."""
from pathlib import Path
import json,re,shutil
root=Path('/mnt/build/ravynOS');win=Path('/mnt/c/Users/Whoever/Documents/ravynOS');logs=root/'logs'
names=('monterey-symlink-native-test.log','monterey-data-prefix-native-test.log','monterey-builder-symlink-fsck.log','monterey-builder-symlink-mount.log','monterey-builder-checkpoint-halt.log','monterey-builder-symlink-reboot.log','monterey-metadata-attempt2-start.log')
for name in names:shutil.copy2(win/'logs'/name,logs/name)
read=lambda name:(logs/name).read_text(errors='replace').replace('\r','')
link=read(names[0]);prefix=read(names[1]);mount=read(names[3])
checks={
 'symlink_extract':bool(re.search(r'^extract .*symlink-fixture.yaa records=3 files=1 dirs=1 symlinks=1 data_bytes=16 normalized_compressed=0$',link,re.M)),
 'symlink_metadata':bool(re.search(r'^metadata .*symlink-fixture.yaa records=3 files=1 dirs=1 symlinks=1 data_bytes=0 normalized_compressed=0$',link,re.M)),
 'both_helpers_verify_symlink':len(re.findall(r'^verify .*symlink-fixture.yaa records=3 files=1 dirs=1 symlinks=1 data_bytes=16 normalized_compressed=0$',link,re.M))==2,
 'independent_link_attribute_target_absent':'\nSYMLINK_XATTR_ONLY_LINK_PASS\n' in link,
 'prefix_selects_five_of_six':bool(re.search(r'^verify .*prefix-fixture.yaa records=5 files=2 dirs=2 symlinks=1 data_bytes=2097171 normalized_compressed=1$',prefix,re.M)),
 'prefix_external_md5':'= 864483d90fccf1e067a26626ad30115f' in prefix,
 'invalid_prefix_rejected':'\ninvalid_prefix_exit:1\n' in prefix,
 'unfiltered_fixture_compatible':bool(re.search(r'^verify .*data-utils/fixture.yaa records=5 files=2 dirs=2 symlinks=1 data_bytes=2097171 normalized_compressed=1$',prefix,re.M)),
 'hfs_full_check_after_reboot':'** The volume MontereyLab appears to be OK.' in read(names[2]) and '\nHFS_CHECK_EXIT:0\n' in mount,
 'new_media_mounted_readonly':'/dev/disk6 on /Volumes/.ravyn-lab/data-utils (msdos, local, read-only, noowners)' in link,
}
report={'scope':'Native revised-helper regression and builder persistence precheck; not complete System/Data verification or Monterey execution','checks':checks,'passed':all(checks.values()),'build':json.loads((root/'build/yaa-materialize-symlink-darwin19/build-manifest.json').read_text()),'evidence':list(names),'monterey_executed':False}
out=logs/'monterey-symlink-runtime.json';out.write_text(json.dumps(report,indent=2)+'\n');shutil.copy2(out,win/'logs'/out.name)
print(json.dumps({'checks':checks,'passed':report['passed']},indent=2))
if not report['passed']:raise SystemExit(1)
