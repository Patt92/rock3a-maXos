from pathlib import Path
import shutil
r=Path('/mnt/build/ravynOS');s=r/'src/ravynos/Kernel/xnu'
before=r/'build/task-identity-mac-hook-20261023-before'
assert not before.exists()
def change(rel,fn):
 p=s/rel;t=p.read_text();u=fn(t);assert u!=t
 b=before/rel;b.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,b);p.write_text(u)
def header(t):
 marker='typedef int mpo_proc_check_get_task_with_flavor_t('
 assert t.count(marker)==1
 t=t.replace(marker,'''typedef int mpo_proc_check_task_id_token_get_task_t(
    kauth_cred_t cred, struct proc_ident *identity,
    mac_policy_task_flavor_v80_t flavor);

'''+marker)
 a='uintptr_t unsupported_slot_99; /* 99: mpo_proc_check_task_id_token_get_task */'
 assert t.count(a)==1
 t=t.replace(a,'mpo_proc_check_task_id_token_get_task_t *mpo_proc_check_task_id_token_get_task; /* 99 */')
 t=t.replace('struct mac_policy_ops_v80, unsupported_slot_99)',
             'struct mac_policy_ops_v80, mpo_proc_check_task_id_token_get_task)')
 t=t.replace('\tif (modern->unsupported_slot_99 != 0) return ENOTSUP;\n','')
 return t
change('security/mac_policy_v80.h',header)
change('security/mac_process.c',lambda t:t+'''
/* Token redemption has its own v80 hook; it is not get_task_with_flavor.
 * Preserve conservative legacy authorization for policies using the old ABI. */
int
mac_proc_check_task_id_token_get_task(struct proc *target, unsigned int flavor)
{
    if (!target || flavor > TASK_FLAVOR_NAME) return EINVAL;
    kauth_cred_t cred = kauth_cred_proc_ref(current_proc());
    int error;
    if (flavor == TASK_FLAVOR_NAME) {
        MAC_CHECK(proc_check_get_task_name, cred, target);
    } else {
        MAC_CHECK(proc_check_get_task, cred, target);
    }
    if (!error) {
        struct proc_ident identity = proc_ident(target);
        MAC_CHECK_V80(proc_check_task_id_token_get_task, (cred, &identity, flavor));
    }
    kauth_cred_unref(&cred);
    return error;
}
''')
change('security/mac_framework.h',lambda t:t.replace(
 'int     mac_proc_check_get_task_v80(kauth_cred_t cred, struct proc *p, unsigned int flavor);',
 'int     mac_proc_check_get_task_v80(kauth_cred_t cred, struct proc *p, unsigned int flavor);\n'
 'int     mac_proc_check_task_id_token_get_task(struct proc *, unsigned int);'))
def token(t):
 t=t.replace('extern struct ucred *kauth_cred_get(void);\n'
   'extern int mac_proc_check_get_task_v80(struct ucred *, struct proc *, unsigned int);',
   'extern int mac_proc_check_task_id_token_get_task(struct proc *, unsigned int);')
 return t.replace('mac_proc_check_get_task_v80(kauth_cred_get(), p, flavor)',
                  'mac_proc_check_task_id_token_get_task(p, flavor)')
change('osfmk/kern/task_ident.c',token)
print('Implemented exact v80 slot 99 and proc credential ownership')
