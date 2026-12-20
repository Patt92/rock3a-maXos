#!/usr/bin/env python3
from pathlib import Path
import hashlib,json,plistlib,re,shutil,time
root=Path('/mnt/build/ravynOS');win=Path('/mnt/c/Users/Whoever/Documents/ravynOS');logs=root/'logs'
patterns=('monterey-builder-*','monterey-stream-*','monterey-full-extract-*','monterey-probe001-*','monterey-neoaa-*','monterey-data-*')
for pattern in patterns:
    for p in (win/'logs').glob(pattern):
        if p.is_file() and p.suffix in ('.log','.txt'):shutil.copy2(p,logs/p.name)
def text(name):return (logs/name).read_text(errors='replace').replace('\r','')
fixture=text('monterey-stream-fixture.log');negative=text('monterey-stream-negative-and-probe.log')
expected=json.loads((root/'build/yaa-materialize-darwin19/fixture-expected.json').read_text())
checks={
 'fixture_extract':'extract /private/var/tmp/fixture.yaa records=5 files=2 dirs=2 symlinks=1 data_bytes=2097171' in fixture,
 'fixture_metadata':'metadata /private/var/tmp/fixture.yaa records=5 files=2 dirs=2 symlinks=1' in fixture,
 'fixture_verify':'verify /private/var/tmp/fixture.yaa records=5 files=2 dirs=2 symlinks=1 data_bytes=2097171' in fixture,
 'fixture_hardlink_inode_check':'verify-links links=1' in fixture,
 'fixture_external_md5':('= '+expected['content_md5']) in fixture,
 'reject_traversal':'\nunsafe_exit:1\n' in negative,
 'reject_truncated':'\ntruncated_exit:1\n' in negative,
 'reject_same_size_tamper':'\ntamper_exit:1\n' in negative,
 'traversal_did_not_escape':'\nescape_absent:0\n' in negative,
 'real_shard_verify':'verify /private/tmp/MONTEREY/payload/payload.001.aar records=584 files=314 dirs=270 symlinks=0 data_bytes=20658' in negative,
 'independent_314_file_content':json.loads((logs/'monterey-probe001-content-verification.json').read_text())['passed'],
 'reused_15_shards_independently_match':json.loads((logs/'monterey-existing-shards-recheck.json').read_text())['complete'],
 'recovered_hfs_full_check':'HFS_CHECK_EXIT:0' in text('monterey-builder-recovery-fsck.log'),
 'genuine_crypto_aes_xts_selftest':'PASSED:' in next((l for l in text('monterey-builder-crypto-boot.log').splitlines() if 'fipspost_post_aes_xts' in l),''),
 'writable_swap_prefix_configured':'vm.swapfileprefix: /Volumes/Volumes/.ravyn-lab/swap/swapfile' in text('monterey-full-extract-attempt2-start.log'),
}
swap_samples=re.findall(r'vm.swapusage: total = ([0-9.]+)M  used = ([0-9.]+)M.*\(encrypted\)', text('monterey-data-tools-check.log'))
checks['actual_encrypted_swap_used']=any(float(used)>0 for total,used in swap_samples)
hardlinks=json.loads((logs/'monterey-hardlink-layout-audit.json').read_text())
checks['post_bom_exact_file_pathset']=hardlinks['bom_missing_expected']==0 and hardlinks['bom_unexpected']==0 and hardlinks['post_bom_path_count']==444715
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
crypto=root/'build/apple-security-inputs/corecrypto.kext/Contents'
report={'timestamp_unix':int(time.time()),'target':'Monterey 12.7.6 / 21H1320 x86_64','hosted_userspace_for_tools':'Catalina 10.15.7 / 19H2','checks':checks,'all_checks_passed':all(checks.values()),'helper_build':json.loads((root/'build/yaa-materialize-darwin19/build-manifest.json').read_text()),'corecrypto':{'bundle_version':plistlib.loads((crypto/'Info.plist').read_bytes())['CFBundleVersion'],'sha256':sha(crypto/'MacOS/corecrypto')},'kernel_sha256':sha(logs/'kernel-syscall536-slide-state.bin'),'first_full_attempt':'kernel panic in AES-XTS dummy initializer; partial target fsck recovered','second_full_attempt':'started and observed live as guest shell PID 32 with extraction child; completion not verified','monterey_userspace_executed':False,'remaining':['complete System payload extraction','materialize and verify 70418 hardlinks','restore and verify complete metadata/data','seed Data from System/Library/Templates/Data and resolve 17 firmlink paths for HFS','run actual Monterey dyld/syscall536 and later services/apps']}
report['verification_scope']='Bounded materializer/crypto tests plus separately reported staging milestones; not full-root or Monterey runtime acceptance.'
extract_path=logs/'monterey-system-extract-verification.json'
extract=json.loads(extract_path.read_text()) if extract_path.exists() else None
hardlink_path=logs/'monterey-hardlinks-progress3.log'
hardlink_text=hardlink_path.read_text(errors='replace').replace('\r','') if hardlink_path.exists() else ''
hardlinks_created=bool(re.search(r'^hardlinks links=70418$',hardlink_text,re.M) and re.search(r'^hardlinks COMPLETE$',hardlink_text,re.M))
report['staging_milestones']={'system_extraction':extract,'hardlinks_created_with_native_inode_checks':hardlinks_created,'hardlink_evidence':str(hardlink_path) if hardlinks_created else None,'post_remount_full_verification':False}
if extract and extract.get('passed'):
    report['second_full_attempt']='All 36 extraction summaries and terminal completion passed independent audit; full target read-back remains pending.'
    report['remaining'].remove('complete System payload extraction')
if hardlinks_created:
    report['remaining']=[('verify 70418 hardlinks after persistence' if x=='materialize and verify 70418 hardlinks' else x) for x in report['remaining']]
metadata_path=logs/'monterey-system-metadata-verification.json'
full_path=logs/'monterey-system-full-verification.json'
metadata=json.loads(metadata_path.read_text()) if metadata_path.exists() else None
full=json.loads(full_path.read_text()) if full_path.exists() else None
link_verify_path=logs/'monterey-links-verify-terminal-check.log'
link_verify_text=link_verify_path.read_text(errors='replace').replace('\r','') if link_verify_path.exists() else ''
link_verify=bool(re.search(r'^verify-links links=70418$',link_verify_text,re.M) and re.search(r'^verify-links COMPLETE$',link_verify_text,re.M))
report['staging_milestones'].update(system_metadata=metadata,system_full_readback=full,post_remount_hardlinks_verified=link_verify,post_remount_full_verification=bool(full and full.get('passed') and link_verify))
revised=logs/'monterey-symlink-runtime.json'
if revised.exists():report['revised_helper_regressions']=json.loads(revised.read_text())
if full and full.get('passed'):
    report['second_full_attempt']='All 36 System shards passed extraction, metadata and post-remount complete byte/expected-metadata read-back; declared HFS storage normalizations apply. Data/layout/runtime remain separate.'
    report['remaining']=[x for x in report['remaining'] if x!='restore and verify complete metadata/data']
if link_verify:report['remaining']=[x for x in report['remaining'] if x!='verify 70418 hardlinks after persistence']
(logs/'monterey-materializer-runtime.json').write_text(json.dumps(report,indent=2)+'\n')
for name in ('monterey-materializer-runtime.json','monterey-yaa-record-audit.json','monterey-probe001-records.json','monterey-probe001-content-verification.json','monterey-existing-shards-recheck.json','monterey-firmlink-layout-audit.json','monterey-neoaa-transfer.json','monterey-probe001-transfer.json','monterey-hardlink-layout-audit.json','monterey-data-template-audit.json'):
    shutil.copy2(logs/name,win/'logs'/name)
print(json.dumps({'checks':checks,'all_checks_passed':report['all_checks_passed']},indent=2))
if not report['all_checks_passed']:raise SystemExit(1)
