/* cpu_bo.h - the V3D user client's buffer requests answered in user space for the ROCK 3A CPU
 * renderer (cpu_bo.c).
 *
 * MalumV3DMetal.m allocates, maps, imports and releases its GPU memory through the V3D user client
 * (malum-kext/v3d_jobs.h). The RK3568 has no V3D: CpuDevice.m sets gDev.conn to
 * MALUM_ROCK3A_CPU_CONN and renames the plug-in's IOKit calls to the rock3a_bo_* functions below.
 * For that connection they keep the memory in the process and register it with the CPU back end's
 * memory registry (mfcpu_mem.h), so a buffer's handle and address are the ones mfcs/mfrp (mfcpu)
 * read. Every other connection goes to IOKit unchanged.
 *
 * Answered: CREATE_BUFFER, RELEASE_BUFFER, SYNC_BUFFER, IMPORT_SURFACE and the mapping of a buffer.
 * Everything else (V3D jobs, GPU info, the display selectors) fails with kIOReturnUnsupported and is
 * logged once per selector; the plug-in then keeps its CPU paths for those.
 */
#ifndef MALUM_ROCK3A_CPU_BO_H
#define MALUM_ROCK3A_CPU_BO_H

/* Not a Mach port name: an IPC table index of 0xffffff is out of reach. */
#define MALUM_ROCK3A_CPU_CONN 0xfffffff0u

#define IOConnectCallScalarMethod rock3a_bo_call_scalar
#define IOConnectCallMethod rock3a_bo_call_method
#define IOConnectCallStructMethod rock3a_bo_call_struct
#define IOConnectMapMemory64 rock3a_bo_map
#define IOConnectUnmapMemory64 rock3a_bo_unmap

/* A no-copy buffer's memory (-newBufferWithBytesNoCopy:) bound in place: registered like a buffer of this
 * file, but neither mapped nor freed by it. MalumV3DMetal.m calls these where the Pi keeps a mirror copy it
 * refreshes for every pass (WindowServer's 33 MB wallpaper: 45 % of its drawing thread). adopt answers 0
 * for memory that is not page-aligned (the GPU imports whole pages); the caller then mirrors it. disown
 * ignores a handle that is not an adoption of `host` (a buffer that only borrows a texture's handle). */
int rock3a_bo_adopt(void *host, unsigned long length, unsigned *handle, unsigned *va);
void rock3a_bo_disown(unsigned handle, const void *host);
#define MALUM_HOST_BUFFER_ADOPT rock3a_bo_adopt
#define MALUM_HOST_BUFFER_DISOWN rock3a_bo_disown

#endif
