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

#endif
