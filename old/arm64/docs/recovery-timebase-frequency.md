# ARM Recovery timebase correction

The ARM platform reader used unsigned long pointers for four-byte device-tree frequency properties. On LP64, it consumed the following word as well: the next CPU node's property count, 10. The reported frequency became 54000000 + (10 << 32) = 43,003,672,960 Hz.

Kernel sleep used the low 32-bit divisor and still worked. The full value fed mach_timebase_info, so CoreFoundation converted a five-second timeout into 215,018,364,800 ticks, roughly 66 minutes at the real54MHz counter. This blocked Cocoa hardware-information initialization.

pexpert/arm/pe_identify_machine.c now reads four-byte cells through uint32_t pointers; explicit eight-byte handling remains.

Cold control43 reports ratio1562500/67193239 and reproduces the wrong floating conversion. Cold44 reports500/27, CNTFRQ_EL0=54MHz and270,000,000 ticks for five seconds. All21 native metadata/timebase/FP checks pass. The real CFRunLoop timeout completes and original Recovery advances.

Evidence is in arm64/logs/arm-recovery-frequency-44-comparison.json, arm-recovery-frequency-44-dt-proof.json and arm-recovery-frequency-44-cold-a-sigsinfo-timing-probe.txt.

Visible usable Recovery/installer acceptance remains open. The diagnostic still overrides failed named Sandbox profile application for original securityd and WindowServer. Complete Sandbox enforcement and native Pi5 support are not established.
