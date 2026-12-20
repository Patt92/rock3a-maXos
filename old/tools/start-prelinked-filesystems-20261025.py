"""Extend the opt-in legacy daemon handoff to start real prelinked VFS modules."""
from pathlib import Path
import difflib
import hashlib
import json
import shutil

r = Path('/mnt/build/ravynOS')
w = Path('/mnt/c/Users/Whoever/Documents/ravynOS')
relative = Path('libkern/c++/OSKext.cpp')
source = r / 'src/ravynos/Kernel/xnu' / relative
before = source.read_text()
start = before.index('OSKext::handleLegacyDaemonStartup(OSDictionary * requestDict)')
end = before.index('\n/*********************************************************************', start)
old = before[start:end]
needle = '\tsetKextdActive();\n'
assert old.count(needle) == 1
block = '''	/* Pure VFS modules have no IOKit personalities to trigger their start.
	 * Monterey's collection loader cannot activate them through this legacy
	 * kernel. Start only executable, prelinked filesystem modules already
	 * admitted by the boot cache. Do not accept new code or explicit-load
	 * modules from the daemon's codeless records.
	 */
	OSDictionary * filesystemKexts = copyKexts();
	OSCollectionIterator * filesystemIterator = filesystemKexts ?
	    OSCollectionIterator::withCollection(filesystemKexts) : NULL;
	if (!filesystemIterator) {
		OSSafeReleaseNULL(filesystemKexts);
		attemptedResult = kOSKextReturnNoMemory;
		return attemptedResult;
	}
	OSString * filesystemID = NULL;
	OSReturn filesystemResult = kOSReturnSuccess;
	const char filesystemPrefix[] = "com.apple.filesystems.";
	while ((filesystemID = OSDynamicCast(OSString,
	    filesystemIterator->getNextObject()))) {
		const char * identifier = filesystemID->getCStringNoCopy();
		if (!identifier || strncmp(identifier, filesystemPrefix,
		    sizeof(filesystemPrefix) - 1)) {
			continue;
		}
		OSKext * filesystem = OSDynamicCast(OSKext,
		    filesystemKexts->getObject(filesystemID));
		if (!filesystem || !filesystem->isPrelinked() ||
		    !filesystem->declaresExecutable() || filesystem->isDriverKit() ||
		    filesystem->getPropertyForHostArch("OSBundleRequireExplicitLoad") == kOSBooleanTrue) {
			continue;
		}
		OSObject * raw = filesystem->getPropertyForHostArch(kIOKitPersonalitiesKey);
		OSDictionary * personalities = OSDynamicCast(OSDictionary, raw);
		if (raw && (!personalities || personalities->getCount())) {
			continue;
		}
		filesystemResult = loadKextWithIdentifier(identifier, /* allowDefer */ false);
		printf("RAVYN-KEXT-LEGACY filesystem start bundle=%s result=%d\\n",
		    identifier, filesystemResult);
		if (filesystemResult != kOSReturnSuccess) {
			break;
		}
	}
	filesystemIterator->release();
	filesystemKexts->release();
	if (filesystemResult != kOSReturnSuccess) {
		attemptedResult = filesystemResult;
		return attemptedResult;
	}
'''
assert 'RAVYN-KEXT-LEGACY filesystem start' not in before
after = before[:start] + old.replace(needle, block + needle) + before[end:]
backup = r / 'build/legacy-filesystem-bootstrap-before-20261025' / relative
assert not backup.exists()
backup.parent.mkdir(parents=True)
backup.write_text(before)
source.write_text(after)
patch = ''.join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), fromfile='a/' + str(relative), tofile='b/' + str(relative)))
report = {'file': str(relative), 'before': hashlib.sha256(before.encode()).hexdigest(), 'after': hashlib.sha256(after.encode()).hexdigest(), 'patch_sha256': hashlib.sha256(patch.encode()).hexdigest(), 'scope': 'Existing explicit kernelmanagerd_legacy opt-in, authenticated startup handoff only. Start real prelinked executable pure filesystems, excluding DriverKit/explicit-load and non-prelinked daemon input. Use existing OSKext loader and real start result. Preserve SystemKC/DriverKit failure and startup allocation failure semantics.', 'runtime': 'UNTESTED; AJ mount_msdos baseline invokes kmutil then fails ENOTSUP; no registered FAT filesystem.'}
for base in (r, w):
    (base / 'patches/legacy-prelinked-filesystem-start-20261025.patch').write_text(patch)
    (base / 'logs/legacy-prelinked-filesystem-start-source-20261025.json').write_text(json.dumps(report, indent=2) + '\n')
shutil.copy2(w / 'tools/start-prelinked-filesystems-20261025.py', r / 'tools/start-prelinked-filesystems-20261025.py')
print(json.dumps(report, indent=2))
