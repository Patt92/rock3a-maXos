# Graphics ID client compatibility

Monterey IOKit's `IOAccelCreateAccelID` opens type zero on `IOService:/IOResources/IODisplayWrangler` and calls selector zero with two scalar inputs and one scalar output. The combined GOP build omitted the existing `IODisplayWranglerUserClients.cpp` allocator and supplied no Wrangler client factory. Native baseline open returned Unsupported and ID creation failed with ID zero.

Original CoreDisplay extended-display startup does not check that allocation result. Its VFB initializer assigns the display-device pointer only for a nonzero acceleration ID. The observed startup crash dereferenced a NULL VFB device in `CGXOnlineEnabledHardwareDisplayDevices+166`. The repair compiles the existing task-owned ID implementation into the combined/family builds and supplies a type-zero factory with normal init, attach, start and failure cleanup. Other types remain unsupported. No Apple binary, signature policy or GPU capability is patched.

Patch: `patches/display-wrangler-accelid-client-20261026-ba.patch`. Three-file replay matches exactly. `tools/build-gop-accelid-clean-20261026-ba.sh IOGraphics` uses a fresh object directory. Kernel remains SHA256 `32b6bc588df53a2b5ceb795806794b42933472ea079c1942f8a65b9219b0b91f`; the72-bundle cache is `c50845d1ef55ac9646055c61752a6289b64945847f1484be94809c454bb36cd9`.

Native validation:16 unique auto IDs allocated/released;16 lifecycle/negative checks pass sequentially, in each of four concurrent processes, and as user501. An initial immediate-close reuse assumption failed; the bounded test correctly allows asynchronous termination. Parallel runs observed reclamation after a10ms retry. Ownership denial, duplicate reservation, double release, wrong type, invalid ID and malformed requests remain enforced.

Original WindowServer owns the real ID client. Cache-UUID-pinned READ-only inspection finds four VFB nodes with valid device pointers and IDs4096..4099. First and cold normal password desktops use WindowServer runs1 without -x, four CPUs and AVX enabled. The cold boot sent zero guest diagnostic commands before the visible password screen. CotEditor strict signature and saved-document reopen pass; genuine Chess accepts a mouse move, engine reply and save. Native CGL still identifies Apple Software Renderer OpenGL2.1, accelerated0. Resource IDs do not provide hardware rendering or Metal.

A later idle check reports14h38m uptime, same WindowServer140/runs1/never exited, followed by real password unlock and Chess interaction. Serial coverage ended after7200sec, so this is idle-recovery evidence rather than continuous stress coverage. Earlier kernel heap corruption and other services remain separate open work.

Evidence: `logs/display-accelid-{diagnosis,runtime,inputs}-20261026-ba.json` and `logs/display-accelid-cold-runtime-20261027-ba.json` plus raw serial/screenshots. The immutable BA baseline is the parent for subsequent app testing; never start it while children exist.
