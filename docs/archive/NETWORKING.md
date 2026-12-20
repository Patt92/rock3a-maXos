# Native networking on stock VMware

Verified 2026-10-28. The normal Monterey 12.7.6 userspace uses the custom Darwin 19.6 kernel, four vCPUs, genuine Apple VMXNET3 driver, VMware NAT and stock VMware EFI. No unlocker or VMware executable patch.

## What was missing

The original AppleI386PCI root asked the generic PCI bridge for placeholder resource windows that the bridge explicitly rejects. Consequently endpoint BARs could have a firmware base but zero allocated size, or no assigned base. The gated VMware host-window implementation derives RAM limits from the actual EFI map, bounds the aperture by MADT IOAPIC/EFI reservations, rejects overlapping described ranges, and gives the real PCI allocator usable windows. VMXNET3 then receives 4 KiB / 4 KiB / 8 KiB memory BARs.

Darwin 19's custom platform also lacked the message-interrupt path. The gated path initializes the existing PCI MSI controller, generates real BSP xAPIC messages and dispatches/acknowledges incoming messages. It uses an 8-bit vector space with kernel vectors reserved. Enabling MSI indiscriminately causes early runtime corruption/code-page panics, including on one CPU. The tested configuration permits MSI allocation only for PCI15ad:07b0 (VMXNET3), before touching other devices' MSI state. Storage and bridge MSI remain unaccepted. This is not an SMP fix or a claim that earlier corruption is solved.

## Verified runtime

BO created AppleVMXNETController/en0 and obtained 192.168.57.170 by DHCP. Gateway and internet ICMP passed three of three packets. Direct DNS queries passed. Certificate-verified HTTPS with an explicit resolved address returned HTTP200/577 bytes. Native clean halt and same-VM cold start preserved automatic DHCP and repeated HTTPS. Original Apple IONetworkingFamily3.4 and AppleVmxnet3Ethernet1.0.10 use unchanged Intel slices; provenance is in the network extraction/staging manifests.

Normal hostname resolution initially failed because mDNSResponder received SIGSYS on absent Monterey syscall546 (tracker_action). BP explicitly registers ENOSYS for that unavailable optional facility, instead of a nonexistent syscall/SIGSYS. It does not claim to implement or successfully update Monterey's tracking database. With that change, unmodified mDNSResponder PID180 remained running, runs1/no exit; ordinary HTTPS to example.com, Apple and GitHub passed with no hosts override. /etc/hosts contains only normal localhost entries.

BP downloaded the official Chocolate Doom3.0.0 DMG inside the guest over HTTPS: HTTP200,4384793 bytes,TLS verification0, SHA256 e5f3161a13f05bfe3e87a8bd1c2c09229403b27cbeae5c996421eea31366bf9b, matching the preserved official installer. Native hdiutil verified and mounted it. A separate user-owned installed copy has the same executable SHA76872094d5db705911143b6fdde74e74b255d146ebdceb07ca9201251ad07394 as the earlier game. PID971/UID501 launched that downloaded copy, restored the saved game and responded to W movement. Audio remains disabled. The first codesign/hash probe used an incorrect /Applications path and failed; the corrected user Applications copy/hash/cmp passed. No new signed-status claim for this older game.

## Bulk transmit limitation and workaround

An824792-byte guest-to-Windows screenshot transfer with TSO enabled exceeded the bounded transfer deadline and left TCP data queued. The interface does not accept ifconfig -tso. The real kernel setting net.inet.tcp.tso changed1->0; a fresh transfer completed in0.03seconds with identical SHA2562ce7e9c73d9493ecbe27a28cd172421c38844f50ca7fdc793d0175600901ebe8. This is a bounded correctness test, not a throughput benchmark. TSO remains unaccepted. A clearly named lab LaunchDaemon applies this global guest TCP setting at boot, retaining software segmentation; its installation and automatic cold-boot application now pass. It affects this VM's TCP stack, not the Windows host.

## Display regression was a console-address flag

The compositor screenshot retained normal wallpaper colors while VNC scanout was wrong. BQ logs raw console base0xf0000001 and normalized physical0xf0000000. The low bits carry PE console mapping flags; initialize_screen strips them with &~3UL. The GOP driver had treated the flag as a byte offset. Applying the same normalization before mapping restores normal login wallpaper/account-icon colors. No arbitrary color conversion or Apple binary patch. Fresh combined graphics build is staged separately; initial GOP-only/mixed-component build artifacts were not promoted.

## Reproduction and limits

Current boot args: ravyn_pci_vmware_windows=1 ravyn_pci_msi=1 ravyn_pci_msi_nic_only=1 intcpumax=0, plus the preserved normal-boot flags. NIC is vmxnet3/NAT with an ordinary PCIe root port. Kernel BP SHA77bf09ed65bf51d2311a60ceb279545a9ea0852a484af846ebe91cacddfd0219. BQ uses that kernel and the corrected GOP bundle. Input manifests and full prelink hashes are authoritative; factory report boilerplate is historical and incorrect about its parent experiment.

BO and BP are now immutable COW ancestors and must never be restarted while their children exist. BQ now passes a clean same-VM cold boot with the queue empty until the correctly colored password screen, automatic DHCP, TSO0 without manual setting, ordinary HTTPS, mDNSResponder179/runs1 and WindowServer139/runs1. The824792-byte send repeats in0.043seconds with the same hash. Actual password login and the Internet-downloaded game PID559/UID501 restore the save with correct colors. BQ is left running as the active checkpoint. Existing platform/service limitations, unsupported tracker metadata, storage MSI, TSO, audio, hardware acceleration, broad stress and final packaging remain open. See PLAN.md and latest NOTES.md for current state.
