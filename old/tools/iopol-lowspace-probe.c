#include <errno.h>
#include <stdio.h>
#include <unistd.h>
struct iopol { int scope, type, policy; };
static int failures;
static void check(const char *name, int cmd, int scope, int type, int policy, int expected_errno, int expected_policy) {
    struct iopol p = {scope, type, policy};
    errno = 0;
    long result = syscall(322, cmd, &p);
    int error = errno;
    int ok = expected_errno ? (result == -1 && error == expected_errno) : (result == 0 && p.policy == expected_policy);
    printf("IOPOL_TEST %s rc=%ld errno=%d policy=%d pass=%d\n", name, result, error, p.policy, ok);
    failures += !ok;
}
int main(void) {
    check("launchd_flag_inherited_on", 1, 0, 9, 0, 0, 1);
    check("unentitled_set_denied", 2, 0, 9, 0, EPERM, 1);
    check("denied_set_preserves_inherited_on", 1, 0, 9, 0, 0, 1);
    check("thread_scope_rejected", 1, 1, 9, 0, EINVAL, 0);
    check("invalid_policy_rejected", 2, 0, 9, 2, EINVAL, 0);
    check("invalid_command_rejected", 99, 0, 9, 0, EINVAL, 0);
    check("unknown_type_rejected", 1, 0, 123, 0, EINVAL, 0);
    check("existing_statfs_get", 1, 0, 4, 0, 0, 0);
    errno=0;
    long rc=syscall(322, 1, (void *)1);
    int ok=rc == -1 && errno == EFAULT;
    printf("IOPOL_TEST bad_pointer rc=%ld errno=%d pass=%d\n",rc,errno,ok);
    failures += !ok;
    printf("IOPOL_RESULT checks=9 failures=%d\n",failures);
    return failures ? 1 : 0;
}
