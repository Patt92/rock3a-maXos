/* Pinned Monterey GOP compatibility policy. No CPU feature or GPU claims.
 * SkyLight's process -x flag does not propagate to CoreDisplay in this build.
 * Select CoreDisplay's real safe-display mode before the original WS main.
 * Inject only into the disposable WindowServer launchd job; retain the Apple
 * executable, its credential changes, and its sandbox initialization.
 */
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

__attribute__((constructor)) static void configure_software_display(void) {
    fprintf(stderr,"RAVYN-SOFTWARE-DISPLAY constructor pid=%d name=%s\n",
            getpid(),getprogname()?getprogname():"unset");
    /* Do not propagate a compatibility library to child processes. */
    unsetenv("DYLD_INSERT_LIBRARIES");
    typedef void (*set_mode_fn)(unsigned char);
    set_mode_fn set_mode=(set_mode_fn)dlsym(RTLD_DEFAULT,"CGXSetServerRunningInSafeMode");
    if(!set_mode) {
        fprintf(stderr,"RAVYN-SOFTWARE-DISPLAY ERROR CoreDisplay mode API unavailable: %s\n",dlerror());
        return;
    }
    set_mode(1);
    int avx=-1,avx2=-1;size_t n=sizeof(avx);
    sysctlbyname("hw.optional.avx1_0",&avx,&n,NULL,0);
    n=sizeof(avx2);sysctlbyname("hw.optional.avx2_0",&avx2,&n,NULL,0);
    fprintf(stderr,"RAVYN-SOFTWARE-DISPLAY pid=%d CoreDisplaySafeMode=1 AVX=%d AVX2=%d\n",getpid(),avx,avx2);
    fflush(stderr);
}
