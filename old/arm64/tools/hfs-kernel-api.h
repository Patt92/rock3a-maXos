/* Existing kernel_sysctlbyname ABI, missing from the installed ARM headers. */
#include <sys/types.h>
#ifdef __cplusplus
extern "C" {
#endif
int kernel_sysctlbyname(const char *, void *, size_t *, void *, size_t);
#ifdef __cplusplus
}
#endif
#define sysctlbyname kernel_sysctlbyname
