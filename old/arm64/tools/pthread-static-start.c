/* Static ARM component startup. The implementation/table are the real pthread
 * sources; this bridge checks their registration at the KEC bootstrap phase. */
#include <mach/kmod.h>
#include <kern/debug.h>
#include <sys/pthread_shims.h>
extern kern_return_t pthread_start(kmod_info_t *, void *);
extern const struct pthread_functions_s pthread_internal_functions;
extern pthread_callbacks_t ravyn_pthread_callbacks;
extern pthread_functions_t pthread_functions;
static int registered;
int ravyn_pthread_component_start(void)
{
    if (registered || pthread_functions)
        panic("ARM pthread: duplicate static/dynamic registration");
    kern_return_t kr = pthread_start(NULL, NULL);
    if (kr != KERN_SUCCESS || pthread_functions != &pthread_internal_functions ||
        !ravyn_pthread_callbacks || !pthread_functions->pthread_init ||
        !pthread_functions->bsdthread_create || !pthread_functions->bsdthread_register ||
        !pthread_functions->psynch_mutexwait || !pthread_functions->workq_setup_thread)
        panic("ARM pthread: component registration failed (%d)", kr);
    registered = 1;
    kprintf("RAVYN ARM pthread: real function table registered, version=%u\n",
        pthread_functions->version);
    return 0;
}