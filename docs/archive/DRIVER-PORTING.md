# Driver bring-up and future hardware ports

The intended workflow is: identify a device, find an existing driver or hardware implementation, adapt it to ravynOS, build a reproducible KEXT, then prove its behavior on the target. This is a source-porting workflow. A Linux module or AUR package is not directly loadable into Darwin/IOKit.

## Current verified example: VMware networking

Original Monterey IONetworkingFamily 3.4 and AppleVmxnet3Ethernet 1.0.10 are reused as unchanged Intel executable slices. The missing work was in our platform: PCI allocation windows and interrupt delivery. A gated VMware-specific host window is derived and checked against the EFI memory map and MADT IOAPIC reservation. MSI is currently limited to VMXNET3 because enabling it for storage/bridges produces early corruption/code-page failures.

Candidate BO passes real en0 creation, DHCP, gateway and internet ICMP, explicit DNS queries and certificate-verified HTTPS. Automatic DHCP and HTTPS pass again after a clean same-VM cold boot. BP restores ordinary hostname resolution by explicitly returning ENOSYS for the unavailable optional tracker_action syscall546; tracker metadata remains unsupported. BQ restores scanout colors by stripping PEconsole mapping flags before framebuffer mapping. Bulk transmit requires software segmentation while TSO remains unaccepted. This is a driver bring-up milestone, not release acceptance. Evidence: logs/network-runtime-20261028-bo.json.

## Reusable port workflow

1. Record exact PCI/USB IDs, ACPI HID/CID, board/firmware and architecture. Pin source, firmware and toolchain provenance.
2. Prefer an existing compatible Darwin/FreeBSD driver. Where Linux has the needed implementation, separate hardware register/firmware logic from Linux device, locking, interrupt, memory and networking interfaces.
3. Implement only the required adaptation layer against genuine IOKit/OS primitives. Preserve ordering, DMA address/mapping constraints, lifetime rules, cancellation and power transitions. Do not satisfy symbols with successful no-ops.
4. Produce a reviewable source patch, standalone KEXT and device-match metadata. Keep experimental behavior opt-in; retain the last known working image.
5. Test on the actual device: attach/detach, interrupt count/acknowledgement, bidirectional data, payload integrity, errors/timeouts, restart and concurrent use. Add suspend/resume and power tests once those platform paths work.

An AI agent can inventory APIs, generate the initial adapter and iterate on compiler/runtime evidence. It still needs the target hardware, firmware, recovery access and meaningful test oracles. Compiler success does not establish DMA or interrupt correctness.

## Future Chromebook gate

Choose one exact board before promising support. First establish firmware/boot handoff, storage and serial recovery; then input and basic display, networking and audio. Accelerated GPU support, embedded-controller behavior and suspend can be separate substantial ports. Keep this after the stock-VM platform is stable; it does not displace the existing macOS userspace or final-priority alternative-DE phases.

References: Linux kernel interface rationale, https://docs.kernel.org/process/stable-api-nonsense.html ; Apple IONetworkingFamily source, https://github.com/apple-oss-distributions/IONetworkingFamily .
