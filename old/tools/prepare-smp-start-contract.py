#!/usr/bin/env python3
"""Repair SMP startup identity/state and preserve the exact pre-edit sources."""
from pathlib import Path
import difflib
import hashlib
import json
import subprocess
import tempfile

root = Path('/mnt/build/ravynOS')
repo = root / 'src/ravynos'
snapshot = root / 'build/smp-start-contract-before'
names = [
    'Kernel/Extensions/IOACPIFamily/ACPICPU.cpp',
    'Kernel/Extensions/IOACPIFamily/ACPICPU.h',
    'Kernel/Extensions/IOACPIFamily/ACPIPlatformExpert.cpp',
    'Kernel/xnu/osfmk/i386/cpu_topology.c',
    'Kernel/xnu/osfmk/i386/machine_routines.c',
]
for name in names:
    saved = snapshot / name
    if not saved.exists():
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_bytes((repo / name).read_bytes())

# Regenerate deterministically from the exact pre-stage snapshots, but refuse
# to discard an intervening change made by another worker.
previous_report = root / 'logs/smp-start-contract-prepare.json'
previous = json.loads(previous_report.read_text())['files'] if previous_report.exists() else {}
for name in names:
    current = (repo / name).read_bytes()
    original = (snapshot / name).read_bytes()
    assert current == original or hashlib.sha256(current).hexdigest() == previous.get(name, {}).get('after_sha256'), name
for name in names:
    (repo / name).write_bytes((snapshot / name).read_bytes())

def replace(name, old, new):
    path = repo / name
    source = path.read_text()
    if new and new in source:
        return
    if not new and old not in source:
        return
    assert source.count(old) == 1, (name, old)
    path.write_text(source.replace(old, new))

replace(names[0], '''void ACPICPU::initCPU(bool boot) {
	(void)boot;
	cpuIC->enableCPUInterrupt(this);
	setCPUState(kIOCPUStateUninitalized);
}''', '''void ACPICPU::prepareInterrupts() {
	/* Install once before startup. initCPU() runs on the target processor
	 * and is called again when a stopped processor is brought online. */
	if (!cpuInterruptEnabled) {
		cpuIC->enableCPUInterrupt(this);
		cpuInterruptEnabled = true;
	}
}

void ACPICPU::initCPU(bool boot) {
	(void)boot;
	prepareInterrupts();
	/* The machine layer calls this on the CPU after it has actually started.
	 * A successful registration request alone must not publish Running. */
	setCPUState(kIOCPUStateRunning);
}''')
replace(names[1], '''	bool startCommonCompleted;
''', '''	bool startCommonCompleted;
	bool cpuInterruptEnabled;
''')
replace(names[1], '''	void markMachineRunning(void) { setCPUState(kIOCPUStateRunning); }
''', '''	void prepareInterrupts(void);
''')
replace(names[2], '''        cpu->initCPU(cpu == bootCPU);
''', '''        cpu->prepareInterrupts();
''')
replace(names[2], '''    /* XNU entered on the BSP already; only APs go through processor_start(). */
    bootCPU->markMachineRunning();
    IOLog("ACPIPlatformExpert: BSP APIC ID %u remains on boot context\\n",
        bootCPU->getAPICID());
''', '''    /* The BSP also needs the second registration phase. It finalizes XNU's
     * topology and binds cpu_datap(0)->cpu_id to its IOCPU before invoking
     * cpu_machine_init() on the existing boot context. It does not send an IPI
     * or reset the BSP. This phase is required even on a one-CPU machine. */
    if (!bootCPU->registerMachineCPU(true)) return false;
    IOLog("ACPIPlatformExpert: BSP APIC ID %u bound on boot context\\n",
        bootCPU->getAPICID());
''')
replace(names[2], '''        next->markMachineRunning();
''', '')
replace(names[3], '''	if (i < ncpus) {
		TOPO_DBG("\\tlcpu %d\\n", cpu_datap(i)->cpu_number);
		processor_start(cpu_datap(i)->cpu_processor);
		return KERN_SUCCESS;
''', '''	if (i >= 0 && i < ncpus) {
		TOPO_DBG("\\tlcpu %d\\n", cpu_datap(i)->cpu_number);
		/* A failed CPU launch must reach the platform caller. Publishing
		 * success here used to hide processor_start() failures. */
		return processor_start(cpu_datap(i)->cpu_processor);
''')
replace(names[4], '''	static uint32_t num_registered = 0;
''', '''	static uint32_t num_registered = 0;
	static kern_return_t registration_error = KERN_SUCCESS;
''')
replace(names[4], '''	/* Register all CPUs first, and track max */
	if (start == FALSE) {
		num_registered++;

		DBG( "registering CPU lapic id %d\\n", lapic_id );

		return register_cpu( lapic_id, processor_out, boot_cpu );
	}
''', '''	/* The LAPIC map is fixed-size, even when MADT supplies x2APIC IDs.
	 * Reject unsupported IDs before register_cpu() can index that map. */
	if (processor_out == NULL || lapic_id >= MAX_LAPICIDS) {
		return KERN_INVALID_ARGUMENT;
	}
	/* register_cpu() cannot roll back every reserved CPU/topology resource.
	 * Once it fails, neither a retry nor topology startup is safe this boot. */
	if (registration_error != KERN_SUCCESS) {
		return registration_error;
	}

	/* Register all CPUs first, and track only successful registrations. */
	if (start == FALSE) {
		if (num_registered >= MAX_CPUS) {
			return KERN_RESOURCE_SHORTAGE;
		}
		DBG( "registering CPU lapic id %d\\n", lapic_id );
		kern_return_t result = register_cpu(lapic_id, processor_out, boot_cpu);
		if (result == KERN_SUCCESS) {
			num_registered++;
		} else {
			registration_error = result;
		}
		return result;
	}
''')

patch = []
files = {}
for name in names:
    before, after = (snapshot / name).read_bytes(), (repo / name).read_bytes()
    patch += difflib.unified_diff(before.decode().splitlines(keepends=True),
        after.decode().splitlines(keepends=True), fromfile='a/' + name, tofile='b/' + name)
    files[name] = {'before_sha256': hashlib.sha256(before).hexdigest(),
        'after_sha256': hashlib.sha256(after).hexdigest()}
output = root / 'patches/smp-start-contract.patch'
output.write_text(''.join(patch))
replay = Path(tempfile.mkdtemp(prefix='smp-start-contract-replay-', dir=root / 'build'))
for name in names:
    target = replay / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((snapshot / name).read_bytes())
subprocess.run(['git', '-C', str(replay), 'apply', '--check', str(output)], check=True)
subprocess.run(['git', '-C', str(replay), 'apply', str(output)], check=True)
assert all((replay / name).read_bytes() == (repo / name).read_bytes() for name in names)
report = {'files': files, 'patch_sha256': hashlib.sha256(output.read_bytes()).hexdigest(),
    'replay_directory': str(replay), 'replay': 'git apply --check; exact five-file byte replay PASS',
    'native_runtime': 'UNTESTED', 'sleep_resume': 'unsupported; no halt/S3 change'}
(root / 'logs/smp-start-contract-prepare.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
