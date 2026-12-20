#!/usr/bin/env python3
"""Exercise the actual SMP startup source with modeled kernel/IOKit boundaries."""
from pathlib import Path
import hashlib
import json
import os
import subprocess

root = Path('/mnt/build/ravynOS')
repo = root / 'src/ravynos'
work = root / 'build/smp-start-contract-host'
work.mkdir(exist_ok=True)

def function(path, name, source_root=repo):
    source = (source_root / path).read_text()
    begin = source.index(name)
    brace = source.index('{', begin)
    depth = 1
    end = brace + 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[begin:end]

acpi = 'Kernel/Extensions/IOACPIFamily/'
platform = (repo / (acpi + 'ACPIPlatformExpert.cpp')).read_text()
begin = platform.index('    /*\n     * Register the complete ACPI CPU set')
end = platform.index('    struct nubEntry_t', begin)
startup = platform[begin:end]
snippets = {
    'platform_cpu_startup': startup,
    'prepare_interrupts': function(acpi + 'ACPICPU.cpp', 'void ACPICPU::prepareInterrupts()'),
    'init_cpu': function(acpi + 'ACPICPU.cpp', 'void ACPICPU::initCPU(bool boot)'),
    'register_machine_cpu': function(acpi + 'ACPICPU.cpp', 'bool ACPICPU::registerMachineCPU(bool start)'),
    'ml_processor_register': 'kern_return_t\n' + function('Kernel/xnu/osfmk/i386/machine_routines.c', 'ml_processor_register('),
    'topology_start_cpu': 'kern_return_t\n' + function('Kernel/xnu/osfmk/i386/cpu_topology.c', 'cpu_topology_start_cpu('),
}
prefix = r'''
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <stdexcept>
#include <vector>
using kern_return_t = int;
using boolean_t = bool;
using cpu_id_t = uintptr_t;
constexpr int KERN_SUCCESS = 0, KERN_FAILURE = 5;
constexpr int KERN_INVALID_ARGUMENT = 4, KERN_RESOURCE_SHORTAGE = 6;
constexpr unsigned MAX_LAPICIDS = 256, MAX_CPUS = 64;
constexpr bool TRUE = true, FALSE = false;
constexpr int kIOCPUStateUninitalized = 0, kIOCPUStateRunning = 1;
#define IOLog(...) ((void)0)
#define TOPO_DBG(...) ((void)0)
#define DBG(...) ((void)0)
#define OSDynamicCast(T, value) dynamic_cast<T *>(value)
static int checks;
#define CHECK(value) do { ++checks; if (!(value)) { std::fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #value); std::exit(2); } } while (0)
static void panic(const char *, ...) { throw std::runtime_error("kernel panic"); }
struct OSObject { virtual ~OSObject() = default; };
struct OSArray { std::vector<OSObject *> objects; unsigned getCount() { return objects.size(); } };
struct OSIterator {
    OSArray *array; unsigned at = 0;
    OSObject *getNextObject() { return at < array->objects.size() ? array->objects[at++] : nullptr; }
    void release() { delete this; }
};
struct OSCollectionIterator {
    static OSIterator *withCollection(OSArray *a) { return new OSIterator{a}; }
};
struct processor { int slot = -1; };
using processor_t = processor *;
struct cpu_data_t { int cpu_number; uint32_t apic; cpu_id_t cpu_id = 0; processor_t cpu_processor; };
static std::vector<cpu_data_t *> cpu_data;
static unsigned requested, registered, sorted, starts, max_published, mp_calls, random_calls;
static int fail_cpu = -1, fail_registration = -1;
static uint32_t bsp;
static struct { int max_cpus; } machine_info;
static cpu_data_t *cpu_datap(int cpu) { CHECK(cpu >= 0 && unsigned(cpu) < cpu_data.size()); return cpu_data[cpu]; }
static uint32_t ml_get_apicid(uint32_t cpu) { return cpu == 0 ? bsp : cpu_data.at(cpu)->apic; }
static uint32_t ml_get_cpuid(uint32_t apic) {
    for (unsigned i = 0; i < cpu_data.size(); ++i) if (cpu_data[i]->apic == apic) return i;
    return UINT32_MAX;
}
static kern_return_t register_cpu(uint32_t apic, processor_t *out, bool boot) {
    if (int(registered) == fail_registration) return KERN_FAILURE;
    CHECK(boot == (registered == 0));
    auto *p = new processor;
    auto *c = new cpu_data_t{int(registered), apic, 0, p};
    cpu_data.push_back(c); *out = p; ++registered;
    return KERN_SUCCESS;
}
static void cpu_topology_sort(int count) {
    CHECK(count == int(requested)); CHECK(registered == requested); ++sorted;
    std::sort(cpu_data.begin() + 1, cpu_data.end(), [](auto *a, auto *b) { return a->apic < b->apic; });
    for (unsigned i = 0; i < cpu_data.size(); ++i) { cpu_data[i]->cpu_number = i; cpu_data[i]->cpu_processor->slot = i; }
}
static void mp_cpus_call_cpu_init(uint32_t cpu) { CHECK(cpu > 0 && cpu < requested); ++mp_calls; }
static void random_cpu_init(uint32_t cpu) { CHECK(cpu > 0 && cpu < requested); ++random_calls; }
static kern_return_t processor_start(processor_t);
static kern_return_t cpu_topology_start_cpu(int);
static kern_return_t ml_processor_register(cpu_id_t, uint32_t, processor_t *, bool, bool);
struct ACPICPU;
struct Controller { unsigned enabled = 0; void enableCPUInterrupt(ACPICPU *) { ++enabled; } };
struct ACPICPU : OSObject {
    uint32_t apicId, logical = UINT32_MAX;
    bool cpuInterruptEnabled = false;
    int state = kIOCPUStateUninitalized;
    Controller controller;
    Controller *cpuIC = &controller;
    processor_t machProcessor = nullptr;
    explicit ACPICPU(uint32_t apic) : apicId(apic) {}
    bool start(void *) { return true; }
    bool startCommon() { CHECK(registered == requested); ++max_published; machine_info.max_cpus = requested; return true; }
    uint32_t getAPICID() { return apicId; }
    uint32_t getCPUNumber() { return logical; }
    void assignLogicalNumber(uint32_t number) { logical = number; }
    void setCPUState(int next) { state = next; }
    void prepareInterrupts();
    void initCPU(bool boot);
    bool registerMachineCPU(bool start);
};
static kern_return_t processor_start(processor_t p) {
    CHECK(sorted == 1); CHECK(max_published == requested); CHECK(p->slot >= 0); ++starts;
    auto *c = cpu_datap(p->slot);
    CHECK(c->cpu_id != 0);
    if (p->slot == fail_cpu) return KERN_FAILURE;
    auto *cpu = reinterpret_cast<ACPICPU *>(c->cpu_id);
    CHECK(cpu->getCPUNumber() == unsigned(p->slot));
    CHECK(cpu->getAPICID() == c->apic);
    CHECK(cpu->state == kIOCPUStateUninitalized);
    cpu->initCPU(p->slot == 0);
    return KERN_SUCCESS;
}
struct ACPIPlatformExpert { OSArray *cpuArray; bool startCPUs(); };
'''
suffix = r'''
int main(int argc, char **argv) {
    const bool retry = argc == 2 && std::strcmp(argv[1], "retry") == 0;
    CHECK(argc == 5 || retry);
    requested = retry ? 1 : std::strtoul(argv[1], nullptr, 0);
    fail_cpu = retry ? -1 : std::atoi(argv[2]);
    fail_registration = retry ? 0 : std::atoi(argv[3]);
    const int sparse = retry ? 1 : std::atoi(argv[4]);
    CHECK(requested > 0 && requested <= 64);
    bsp = sparse ? 23 : 0;
    processor_t untouched = reinterpret_cast<processor_t>(uintptr_t(0x1234));
    if (retry) {
        CHECK(ml_processor_register(0, bsp, &untouched, true, false) == KERN_FAILURE);
        CHECK(registered == 0); fail_registration = -1;
        CHECK(ml_processor_register(0, bsp, &untouched, true, false) == KERN_FAILURE);
        CHECK(ml_processor_register(0, bsp, &untouched, true, true) == KERN_FAILURE);
        CHECK(registered == 0); CHECK(starts == 0); CHECK(sorted == 0);
    } else {
        CHECK(ml_processor_register(0, MAX_LAPICIDS, &untouched, true, false) == KERN_INVALID_ARGUMENT);
        CHECK(ml_processor_register(0, UINT32_MAX, &untouched, true, false) == KERN_INVALID_ARGUMENT);
        CHECK(ml_processor_register(0, bsp, nullptr, true, false) == KERN_INVALID_ARGUMENT);
        CHECK(ml_processor_register(0, MAX_LAPICIDS, &untouched, true, true) == KERN_INVALID_ARGUMENT);
        CHECK(untouched == reinterpret_cast<processor_t>(uintptr_t(0x1234)));
        CHECK(registered == 0); CHECK(sorted == 0); CHECK(starts == 0);
    }
    OSArray array;
    std::vector<ACPICPU *> cpus;
    for (unsigned i = 0; i < requested; ++i) {
        const uint32_t apic = i == 0 ? bsp : sparse ? 40 + i * 3 : i;
        auto *cpu = new ACPICPU(apic);
        cpus.push_back(cpu);
    }
    // Firmware enumeration is deliberately reversed: BSP last, APs descending.
    for (auto it = cpus.rbegin(); it != cpus.rend(); ++it) array.objects.push_back(*it);
    ACPIPlatformExpert platform{&array};
    const bool success = platform.startCPUs();
    CHECK(success == (fail_cpu < 0 && fail_registration < 0 && !retry));
    if (fail_registration >= 0 || retry) {
        CHECK(starts == 0); CHECK(sorted == 0); CHECK(max_published == 0);
        CHECK(mp_calls == 0); CHECK(random_calls == 0);
    } else {
        CHECK(sorted == 1); CHECK(registered == requested);
        CHECK(starts == (fail_cpu < 0 ? requested : unsigned(fail_cpu + 1)));
        CHECK(mp_calls == starts - 1); CHECK(random_calls == starts - 1);
        for (unsigned i = 0; i < requested; ++i) {
            auto *cpu = cpus[i];
            CHECK(cpu->logical == i);
            CHECK(cpu->controller.enabled == 1);
            const bool running = fail_cpu < 0 || int(i) < fail_cpu;
            CHECK(cpu->state == (running ? kIOCPUStateRunning : kIOCPUStateUninitalized));
            if (running) {
                CHECK(cpu_data[i]->cpu_id == reinterpret_cast<uintptr_t>(cpu));
                CHECK(cpu_data[i]->cpu_processor == cpu->machProcessor);
                // Restart callback must keep interrupt installation idempotent.
                cpu->initCPU(false); CHECK(cpu->controller.enabled == 1);
            }
        }
        const unsigned before = starts;
        for (int outside : {-1, int(requested), int(requested + 1), 0x7fffffff}) {
            CHECK(cpu_topology_start_cpu(outside) == KERN_FAILURE);
            CHECK(starts == before);
        }
        if (requested == MAX_CPUS) {
            CHECK(ml_processor_register(0, 255, &untouched, false, false) == KERN_RESOURCE_SHORTAGE);
            CHECK(registered == requested);
        }
    }
    for (auto *cpu : cpus) delete cpu;
    for (auto *c : cpu_data) { delete c->cpu_processor; delete c; }
    std::printf("PASS %d checks\n", checks);
    return 0;
}
'''
source = prefix + '\n'.join(snippets[key] for key in (
    'prepare_interrupts', 'init_cpu', 'register_machine_cpu',
    'ml_processor_register', 'topology_start_cpu'))
source += '\nbool ACPIPlatformExpert::startCPUs() {\n' + startup + '\nreturn true;\n}\n' + suffix
(work / 'test.cpp').write_text(source)
command = ['clang++', '-std=c++17', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
    '-fsanitize=undefined,address', '-fno-sanitize-recover=all', str(work / 'test.cpp'), '-o', str(work / 'test')]
subprocess.run(command, check=True)
cases = []
total = 0
for count in (1, 2, 4, 8, 16, 32, 64):
    for sparse in (0, 1):
        scenarios = [(-1, -1)] + [(i, -1) for i in range(count)] + [(-1, i) for i in range(count)]
        for failure, registration in scenarios:
            result = subprocess.run([str(work / 'test'), str(count), str(failure), str(registration), str(sparse)],
                check=True, text=True, capture_output=True)
            checked = int(result.stdout.split()[1])
            total += checked
            cases.append({'cpus': count, 'sparse_apic': bool(sparse), 'failed_start': failure,
                'failed_registration': registration, 'checks': checked})
retry_result = subprocess.run([str(work / 'test'), 'retry'], check=True, text=True, capture_output=True)
retry_checks = int(retry_result.stdout.split()[1])
total += retry_checks
cases.append({'cpus': 1, 'registration_failure_then_retry': True, 'checks': retry_checks})
report = {'status': 'PASS', 'cases': len(cases), 'checks': total, 'compiler_command': command,
    'extracted_sha256': {key: hashlib.sha256(value.encode()).hexdigest() for key, value in snippets.items()},
    'boundary': 'Actual extracted registration/startup/callback source; IOKit, topology sort, processor start and hardware are host models. Not native boot, SMP race, sleep or scheduler evidence.',
    'results': cases}
# Negative control: the exact old topology wrapper must fail the same startup
# contract when the modeled processor refuses to launch CPU 1. This confirms
# that the suite detects the pre-fix defect rather than just executing code.
old_topology = 'kern_return_t\n' + function('Kernel/xnu/osfmk/i386/cpu_topology.c',
    'cpu_topology_start_cpu(', root / 'build/smp-start-contract-before')
negative = source.replace(snippets['topology_start_cpu'], old_topology)
assert negative != source
(work / 'negative.cpp').write_text(negative)
negative_command = [arg.replace('/test.cpp', '/negative.cpp') if arg.endswith('/test.cpp')
    else arg.replace('/test', '/negative') if arg.endswith('/test') else arg for arg in command]
subprocess.run(negative_command, check=True)
negative_env = os.environ.copy()
# The expected assertion exits before fixture cleanup; positive cases retain
# leak detection, while this control still runs ASan/UBSan memory checks.
negative_env['ASAN_OPTIONS'] = 'detect_leaks=0'
negative_result = subprocess.run([str(work / 'negative'), '8', '1', '-1', '1'],
    text=True, capture_output=True, env=negative_env)
assert negative_result.returncode == 2, negative_result
assert 'success == (fail_cpu < 0 && fail_registration < 0 && !retry)' in negative_result.stderr
report['negative_control'] = {'exact_before_topology_wrapper': 'rejected as expected',
    'cpus': 8, 'failed_start': 1, 'returncode': negative_result.returncode,
    'stderr': negative_result.stderr}
old_registration = 'kern_return_t\n' + function('Kernel/xnu/osfmk/i386/machine_routines.c',
    'ml_processor_register(', root / 'build/smp-start-contract-before')
negative_registration = source.replace(snippets['ml_processor_register'], old_registration)
(work / 'negative-registration.cpp').write_text(negative_registration)
registration_command = [arg.replace('/test.cpp', '/negative-registration.cpp') if arg.endswith('/test.cpp')
    else arg.replace('/test', '/negative-registration') if arg.endswith('/test') else arg for arg in command]
subprocess.run(registration_command, check=True)
registration_result = subprocess.run([str(work / 'negative-registration'), 'retry'],
    text=True, capture_output=True, env=negative_env)
assert registration_result.returncode == 2, registration_result
assert 'ml_processor_register' in registration_result.stderr
report['negative_registration_control'] = {'exact_before_registration_function': 'rejected as expected',
    'cpus': 1, 'registration_failure_then_retry': True, 'returncode': registration_result.returncode,
    'stderr': registration_result.stderr}
(root / 'logs/smp-start-contract-host.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({key: value for key, value in report.items() if key != 'results'}, indent=2))
