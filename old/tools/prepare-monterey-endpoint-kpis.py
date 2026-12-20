#!/usr/bin/env python3
"""Backport EndpointSecurity KPIs from pinned XNU8020; retain Darwin19 layouts."""
from pathlib import Path
import hashlib, json, shutil, difflib
ROOT=Path('/mnt/build/ravynOS'); SRC=ROOT/'src/ravynos/Kernel/xnu'
SNAP=ROOT/'build/monterey-endpoint-kpis-before-20261022'
if SNAP.exists(): raise SystemExit('refusing to overwrite EndpointSecurity KPI snapshot')
SNAP.mkdir()
changes={}
def edit(rel, transform):
    p=SRC/rel; before=p.read_text(); after=transform(before)
    if before==after: raise RuntimeError('no change: '+rel)
    out=SNAP/rel; out.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(p,out)
    p.write_text(after); changes[rel]={'before_sha256':hashlib.sha256(before.encode()).hexdigest(),'after_sha256':hashlib.sha256(after.encode()).hexdigest()}
def rep(s,a,b):
    if s.count(a)!=1: raise RuntimeError('replacement count '+str(s.count(a))+': '+a[:100])
    return s.replace(a,b,1)

def kalloc_header(s):
    s=rep(s,'#include <mach/vm_types.h>','#include <mach/vm_types.h>\n#include <kern/zalloc.h>')
    s=rep(s,'/* Private isolated data-heap backend used by modern IOKit allocation APIs. */','''/* External Monterey KPIs use opaque, unprocessed type descriptors. */
struct kalloc_type_view;
typedef struct kalloc_type_view *kalloc_type_view_t;
extern void *kalloc_data_external(vm_size_t size, zalloc_flags_t flags);
extern void kfree_data_external(void *address, vm_size_t size);
extern void *kalloc_type_impl_external(kalloc_type_view_t view, zalloc_flags_t flags);
extern void kfree_type_impl_external(kalloc_type_view_t view, void *address);
extern void *OSObject_typed_operator_new(kalloc_type_view_t view, vm_size_t size);
extern void OSObject_typed_operator_delete(kalloc_type_view_t view, void *address, vm_size_t size);
/* Private common backend: flags are masked to the external KPI contract. */
extern void *ravyn_kalloc_flags(vm_size_t size, zalloc_flags_t flags);
extern vm_size_t ravyn_kalloc_type_size(kalloc_type_view_t view);

/* Private isolated data-heap backend used by modern IOKit allocation APIs. */''')
    return s
edit('osfmk/kern/kalloc.h',kalloc_header)
edit('osfmk/kern/zalloc.h',lambda s:rep(s,'/* selective version of zalloc */\nextern void *   zalloc_canblock(','''/* No page wait, retaining kalloc request-size/tag accounting. */
extern void *   zalloc_nopagewait_tag(zone_t zone, vm_size_t reqsize, vm_tag_t tag);

/* selective version of zalloc */
extern void *   zalloc_canblock('''))
edit('osfmk/kern/zalloc.c',lambda s:rep(s,'void *\nzalloc_canblock_tag(zone_t zone, boolean_t canblock, vm_size_t reqsize, vm_tag_t tag)', '''void *
zalloc_nopagewait_tag(zone_t zone, vm_size_t reqsize, vm_tag_t tag)
{
	return zalloc_internal(zone, TRUE, TRUE, reqsize, tag);
}

void *
zalloc_canblock_tag(zone_t zone, boolean_t canblock, vm_size_t reqsize, vm_tag_t tag)'''))
def kalloc_source(s):
    s=rep(s,'void *\nkalloc_canblock(\n\tvm_size_t             *psize,\n\tboolean_t             canblock,\n\tvm_allocation_site_t *site)', '''static void *
kalloc_canblock_internal(
	vm_size_t             *psize,
	boolean_t             canblock,
	boolean_t             nopagewait,
	vm_allocation_site_t *site)''')
    start=s.index('static void *\nkalloc_canblock_internal('); end=s.index('\nvoid *\nkalloc_external(',start)
    body=s[start:end]
    if body.count('tag, KMA_ATOMIC)')!=2: raise RuntimeError('large allocation call count')
    body=body.replace('tag, KMA_ATOMIC)','tag, KMA_ATOMIC | (nopagewait ? KMA_NOPAGEWAIT : 0))')
    body=rep(body,'addr =  zalloc_canblock_tag(z, canblock, size, tag);','addr = nopagewait ? zalloc_nopagewait_tag(z, size, tag) :\n\t    zalloc_canblock_tag(z, canblock, size, tag);')
    body+='''
/* Keep every legacy caller on its original blocking/allocation path. */
void *
kalloc_canblock(vm_size_t *psize, boolean_t canblock, vm_allocation_site_t *site)
{
	return kalloc_canblock_internal(psize, canblock, FALSE, site);
}

void *
ravyn_kalloc_flags(vm_size_t size, zalloc_flags_t flags)
{
	/* XNU8020 external wrappers discard NOFAIL, tags and private flags. */
	flags &= Z_NOWAIT | Z_NOPAGEWAIT | Z_ZERO;
	if (size >> VM_KERNEL_POINTER_SIGNIFICANT_BITS) return NULL;
	boolean_t canblock = (flags & Z_NOWAIT) == 0;
	boolean_t nopagewait = canblock && (flags & Z_NOPAGEWAIT);
	VM_ALLOC_SITE_STATIC(VM_TAG_BT, VM_KERN_MEMORY_KALLOC);
	vm_size_t actual_size = size;
	void *address = kalloc_canblock_internal(&actual_size, canblock, nopagewait, &site);
	if (address && (flags & Z_ZERO)) bzero(address, size);
	return address;
}
'''
    s=s[:start]+body+s[end:]
    s=rep(s,'void *\nravyn_kalloc_data(vm_size_t size, boolean_t zero)\n{\n    if (size >> VM_KERNEL_POINTER_SIGNIFICANT_BITS) return NULL;', '''static void *
ravyn_kalloc_data_flags(vm_size_t size, zalloc_flags_t flags)
{
    flags &= Z_NOWAIT | Z_NOPAGEWAIT | Z_ZERO;
    if (size >> VM_KERNEL_POINTER_SIGNIFICANT_BITS) return NULL;''')
    s=rep(s,'address = zalloc_canblock_tag(zone, TRUE, size, VM_KERN_MEMORY_KALLOC);', '''address = ((flags & Z_NOPAGEWAIT) && !(flags & Z_NOWAIT)) ?
            zalloc_nopagewait_tag(zone, size, VM_KERN_MEMORY_KALLOC) :
            zalloc_canblock_tag(zone, (flags & Z_NOWAIT) == 0, size, VM_KERN_MEMORY_KALLOC);''')
    s=rep(s,'/* Validate before page rounding; never wrap an overflow sentinel. */','''/* Large NOWAIT allocations fail without entering VM, as in XNU8020. */
        if (flags & Z_NOWAIT) return NULL;
        /* Validate before page rounding; never wrap an overflow sentinel. */''')
    s=rep(s,'VM_KERN_MEMORY_KALLOC, KMA_ATOMIC) == KERN_SUCCESS)', 'VM_KERN_MEMORY_KALLOC, KMA_ATOMIC |\n            ((flags & Z_NOPAGEWAIT) ? KMA_NOPAGEWAIT : 0)) == KERN_SUCCESS)')
    s=rep(s,'if (address && zero) bzero(address, size);\n    return address;\n}\n\nvoid\nravyn_kfree_data', '''if (address && (flags & Z_ZERO)) bzero(address, size);
    return address;
}

void *
ravyn_kalloc_data(vm_size_t size, boolean_t zero)
{
    return ravyn_kalloc_data_flags(size, zero ? Z_ZERO : Z_WAITOK);
}

void *
kalloc_data_external(vm_size_t size, zalloc_flags_t flags)
{
    return ravyn_kalloc_data_flags(size, flags);
}

void
kfree_data_external(void *address, vm_size_t size)
{
    ravyn_kfree_data(address, size);
}

void
ravyn_kfree_data''')
    return s
edit('osfmk/kern/kalloc.c',kalloc_source)

def iolib(s):
    s=rep(s,'void\nIOFreePageable(void * address, vm_size_t size)', '''void *
IOMallocPageableZero(vm_size_t size, vm_size_t alignment)
{
	/* Avoid the legacy small allocator's alignment-mask array for >page. */
	if (alignment > page_size) return NULL;
	void *address = IOMallocPageable(size, alignment);
	if (address) bzero(address, size);
	return address;
}

void
IOFreePageable(void * address, vm_size_t size)''')
    s=rep(s,'static vm_size_t\nravyn_iokit_fixed_size(kalloc_type_view_t view)', 'vm_size_t\nravyn_kalloc_type_size(kalloc_type_view_t view)')
    s=s.replace('ravyn_iokit_fixed_size(view)','ravyn_kalloc_type_size(view)')
    s+='''
/* Private external typed KPIs differ from IOMallocTypeImpl: caller flags
 * control zeroing/waiting, and NOFAIL is not in the external KPI mask. */
void *
kalloc_type_impl_external(kalloc_type_view_t view, zalloc_flags_t flags)
{
    return ravyn_kalloc_flags(ravyn_kalloc_type_size(view), flags);
}

void
kfree_type_impl_external(kalloc_type_view_t view, void *address)
{
    IOFreeTypeImpl(view, address);
}
'''
    return s
edit('iokit/Kernel/IOLib.cpp',iolib)
edit('iokit/IOKit/IOLib.h',lambda s:rep(s,'void * IOMallocPageable(vm_size_t size, vm_size_t alignment)', 'void * IOMallocPageableZero(vm_size_t size, vm_size_t alignment) __attribute__((alloc_size(1)));\nvoid * IOMallocPageable(vm_size_t size, vm_size_t alignment)'))

def osobject(s):
    s=rep(s,'bool\nOSObject::init()', '''/* Match XNU8020's unprocessed external descriptor/default-heap path.
 * Inherited structors may request more bytes than their parent's type. */
void *
OSObject_typed_operator_new(kalloc_type_view_t view, vm_size_t size)
{
#if IOTRACKING
	if (kIOTracking & gIOKitDebug) return OSMetaClass::trackedNew(size);
#endif
	vm_size_t type_size = ravyn_kalloc_type_size(view);
	void *mem = size <= type_size ?
	    kalloc_type_impl_external(view, Z_WAITOK | Z_ZERO) :
	    ravyn_kalloc_flags(size, Z_WAITOK | Z_ZERO);
	assert(mem);
	OSIVAR_ACCUMSIZE(size);
	return mem;
}

void
OSObject_typed_operator_delete(kalloc_type_view_t view, void *mem, vm_size_t size)
{
	if (!mem) return;
#if IOTRACKING
	if (kIOTracking & gIOKitDebug) return OSMetaClass::trackedDelete(mem, size);
#endif
	if (size <= ravyn_kalloc_type_size(view)) {
		kfree_type_impl_external(view, mem);
	} else {
		if (ravyn_kalloc_is_data(mem)) panic("OSObject typed free: data heap mismatch");
		kfree(mem, size);
	}
	OSIVAR_ACCUMSIZE(-size);
}

bool
OSObject::init()''')
    return s
edit('libkern/c++/OSObject.cpp',osobject)
edit('bsd/kern/kern_proc.c',lambda s:rep(s,'int\nproc_selfpid(void)', '''int
proc_starttime(proc_t p, struct timeval *tv)
{
	if (p == PROC_NULL || tv == NULL) return EINVAL;
	tv->tv_sec = p->p_start.tv_sec;
	tv->tv_usec = p->p_start.tv_usec;
	return 0;
}

int
proc_selfpid(void)'''))

def kern_prot(s):
    helper='''/* Keep parent snapshots and task token publication on the same layout. */
static void
proc_calc_audit_token(proc_t p, kauth_cred_t cred, audit_token_t *token)
{
	posix_cred_t pcred = posix_cred_get(cred);
	token->val[0] = cred->cr_audit.as_aia_p->ai_auid;
	token->val[1] = pcred->cr_uid;
	token->val[2] = pcred->cr_gid;
	token->val[3] = pcred->cr_ruid;
	token->val[4] = pcred->cr_rgid;
	token->val[5] = p->p_pid;
	token->val[6] = cred->cr_audit.as_aia_p->ai_asid;
	token->val[7] = p->p_idversion;
}

'''
    s=rep(s,'int\nset_security_token(proc_t p)',helper+'int\nset_security_token(proc_t p)')
    assignments='''	audit_token.val[0] = my_cred->cr_audit.as_aia_p->ai_auid;
	audit_token.val[1] = my_pcred->cr_uid;
	audit_token.val[2] = my_pcred->cr_gid;
	audit_token.val[3] = my_pcred->cr_ruid;
	audit_token.val[4] = my_pcred->cr_rgid;
	audit_token.val[5] = p->p_pid;
	audit_token.val[6] = my_cred->cr_audit.as_aia_p->ai_asid;
	audit_token.val[7] = p->p_idversion;'''
    s=rep(s,assignments,'\tproc_calc_audit_token(p, my_cred, &audit_token);')
    # my_pcred was only used by the extracted assignments.
    start=s.index('int\nset_security_token_task_internal(proc_t p, void *t)'); end=s.index('\nint get_audit_token_pid',start)
    section=s[start:end]
    section=rep(section,'\tposix_cred_t my_pcred;\n','')
    section=rep(section,'\tmy_pcred = posix_cred_get(my_cred);\n','')
    section+='''
/* p and token_out must be valid, as for the pinned reference private KPI.
 * The list lock pins the parent relation while credentials are sampled. */
void
proc_parent_audit_token(proc_t p, audit_token_t *token_out)
{
	proc_list_lock();
	proc_t parent = p->p_pptr;
	kauth_cred_t cred = kauth_cred_proc_ref(parent);
	proc_calc_audit_token(parent, cred, token_out);
	kauth_cred_unref(&cred);
	proc_list_unlock();
}

'''
    return s[:start]+section+s[end:]
edit('bsd/kern/kern_prot.c',kern_prot)
edit('bsd/sys/proc.h',lambda s:rep(s,'extern int proc_selfpid(void);','''extern int proc_selfpid(void);
#ifdef KERNEL_PRIVATE
extern int proc_starttime(proc_t p, struct timeval *tv);
extern void proc_parent_audit_token(proc_t p, audit_token_t *token_out);
#endif'''))
edit('bsd/kern/proc_info.c',lambda s:rep(s,'int\nproc_pidfdlist(proc_t p, user_addr_t buffer, uint32_t  buffersize, int32_t *retval)', '''/* Kernel-buffer variant. Count is capacity/result in records, not bytes.
 * A size query is only a snapshot; callers add margin for concurrent opens. */
int
proc_fdlist(proc_t p, struct proc_fdinfo *buf, size_t *count)
{
	if (p == PROC_NULL || count == NULL) return EINVAL;
	proc_fdlock(p);
	struct filedesc *fdp = p->p_fd;
	size_t written = 0;
	if (buf == NULL) {
		/* Darwin19's lastfile is inclusive and remains zero when empty. */
		for (int fd = fdp->fd_lastfile; fd >= 0; fd--) {
			if (fdp->fd_ofiles[fd] || (fdp->fd_ofileflags[fd] & UF_RESERVED)) {
				written = (size_t)fd + 1;
				break;
			}
		}
	} else {
		for (int fd = 0; fd < fdp->fd_nfiles && written < *count; fd++) {
			struct fileproc *fp = fdp->fd_ofiles[fd];
			if (fp == NULL || (fdp->fd_ofileflags[fd] & UF_RESERVED)) continue;
			file_type_t type = FILEGLOB_DTYPE(fp->f_fglob);
			buf[written].proc_fd = fd;
			buf[written].proc_fdtype = type != DTYPE_ATALK ? type : PROX_FDTYPE_ATALK;
			written++;
		}
	}
	proc_fdunlock(p);
	*count = written;
	return 0;
}

int
proc_pidfdlist(proc_t p, user_addr_t buffer, uint32_t  buffersize, int32_t *retval)'''))
edit('bsd/sys/proc_info.h',lambda s:rep(s,'#ifdef XNU_KERNEL_PRIVATE\n#ifndef pshmnode','''#ifdef KERNEL_PRIVATE
extern int proc_fdlist(proc_t p, struct proc_fdinfo *buf, size_t *count);
#endif

#ifdef XNU_KERNEL_PRIVATE
#ifndef pshmnode'''))

def pipes(s):
    s=rep(s,'\tstruct pipepair *pp = zalloc(pipe_zone);\n\tstruct pipe *rpipe = &pp->pp_rpipe;\n\tstruct pipe *wpipe = &pp->pp_wpipe;\n\n\tif (pp == NULL) {\n\t\treturn ENOMEM;\n\t}\n','\tstruct pipepair *pp = zalloc(pipe_zone);\n\tstruct pipe *rpipe, *wpipe;\n\n\tif (pp == NULL) {\n\t\treturn ENOMEM;\n\t}\n\trpipe = &pp->pp_rpipe;\n\twpipe = &pp->pp_wpipe;\n')
    s=rep(s,'#include <libkern/OSAtomic.h>','#include <libkern/OSAtomic.h>\n#include <machine/atomic.h>')
    s=rep(s,'\tstruct pipe   pp_wpipe;\n};','\tstruct pipe   pp_wpipe;\n\tuint64_t      pp_pipe_id; /* shared by both ends; private pair layout */\n};\n\nstatic _Atomic uint64_t pipe_unique_id = 1;')
    s=rep(s,'\tbzero(pp, sizeof(struct pipepair));','\tbzero(pp, sizeof(struct pipepair));\n\tpp->pp_pipe_id = os_atomic_inc_orig(&pipe_unique_id, relaxed);')
    s=rep(s,'int\nfill_pipeinfo(struct pipe * cpipe, struct pipe_info * pinfo)', '''uint64_t
pipe_id(struct pipe *pipe)
{
	return PIPE_PAIR(pipe)->pp_pipe_id;
}

int
fill_pipeinfo(struct pipe * cpipe, struct pipe_info * pinfo)''')
    return s
edit('bsd/kern/sys_pipe.c',pipes)
edit('bsd/sys/pipe.h',lambda s:rep(s,'extern int pipe_stat(struct pipe *, void *, int);','extern int pipe_stat(struct pipe *, void *, int);\n#ifdef BSD_KERNEL_PRIVATE\nextern uint64_t pipe_id(struct pipe *);\n#endif'))
# Both APIs hold the fd lock and an fp iocount until the ID has been copied.
edit('bsd/kern/kern_descrip.c',lambda s:rep(s,'int\nfp_lookup(proc_t p, int fd, struct fileproc **resultfp, int locked)', '''int
fp_get_pipe_id(proc_t p, int fd, uint64_t *result_pipe_id)
{
	struct fileproc *fp = NULL;
	if (p == PROC_NULL || result_pipe_id == NULL) return EINVAL;
	proc_fdlock(p);
	int error = fp_lookup(p, fd, &fp, 1);
	if (error == 0) {
		struct fileglob *fg = fp->f_fglob;
		if (FILEGLOB_DTYPE(fg) == DTYPE_PIPE) {
			*result_pipe_id = pipe_id((struct pipe *)fg->fg_data);
		} else {
			error = ENOTSUP;
		}
		fp_drop(p, fd, fp, 1);
	}
	proc_fdunlock(p);
	return error;
}

int
fp_lookup(proc_t p, int fd, struct fileproc **resultfp, int locked)'''))
edit('bsd/sys/file.h',lambda s:rep(s,'int fp_getfvp(struct proc *p, int fd, struct fileproc **resultfp, struct vnode  **resultvp);','int fp_getfvp(struct proc *p, int fd, struct fileproc **resultfp, struct vnode  **resultvp);\nint fp_get_pipe_id(proc_t p, int fd, uint64_t *result_pipe_id);'))
exports={
'config/Private.exports':[' _fp_get_pipe_id',' _kalloc_data:_kalloc_data_external',' _kalloc_type_impl:_kalloc_type_impl_external',' _kfree_data:_kfree_data_external',' _kfree_type_impl:_kfree_type_impl_external',' _proc_fdlist',' _proc_parent_audit_token',' _proc_starttime'],
'config/IOKit.exports':[' _IOMallocPageableZero'],
'config/Libkern.exports':[' _OSObject_typed_operator_new',' _OSObject_typed_operator_delete']}
for rel,names in exports.items():
    def append(s,names=names):
        for item in names:
            name=item.strip()
            if any(x.split(':')[0]==name.split(':')[0] for x in s.splitlines()): raise RuntimeError('existing export '+name)
        return s.rstrip()+'\n'+'\n'.join(x.strip() for x in names)+'\n'
    edit(rel,append)
report={'snapshot':str(SNAP),'reference':'src/apple-xnu-8020.140.41-reference','files':changes,'limits':['processed type descriptors remain unsupported','no kernel build or native runtime acceptance yet']}
(ROOT/'logs/monterey-endpoint-kpis-source.json').write_text(json.dumps(report,indent=2)+'\n')
patch=[]
for rel in changes:
    patch.extend(difflib.unified_diff((SNAP/rel).read_text().splitlines(True),(SRC/rel).read_text().splitlines(True),'a/Kernel/xnu/'+rel,'b/Kernel/xnu/'+rel))
(ROOT/'patches/monterey-endpoint-kpis.patch').write_text(''.join(patch))
print(json.dumps({'files':list(changes),'snapshot':str(SNAP)},indent=2))
