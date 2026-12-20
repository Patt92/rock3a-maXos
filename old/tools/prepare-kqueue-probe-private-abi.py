from pathlib import Path
r=Path('/mnt/build/ravynOS');p=r/'tools/kqueue-probe.c';s=p.read_text()
(r/'build/kqueue-probe/source-sdk-private-attempt.c').write_text(s)
s=s.replace('#define PRIVATE 1\n','')
pos=s.index('static long query(')
decl=r'''
/* Private native ABI copied from this kernel's bsd/sys/event.h and
 * bsd/sys/proc_info.h; released SDK strips these definitions. */
struct lab_kevent_qos_s {uint64_t ident;int16_t filter;uint16_t flags;int32_t qos;uint64_t udata;uint32_t fflags,xflags;int64_t data;uint64_t ext[4];};
struct lab_kevent_extinfo {struct lab_kevent_qos_s kqext_kev;uint64_t kqext_sdata;int kqext_status,kqext_sfflags;uint64_t kqext_reserved[2];};
_Static_assert(sizeof(struct lab_kevent_qos_s)==72,"x86_64 native kevent ABI");
_Static_assert(sizeof(struct lab_kevent_extinfo)==104,"x86_64 native extended-note ABI");
#define PROC_PIDDYNKQUEUE_EXTINFO 1
#define PROC_PIDFDKQUEUE_EXTINFO 9
#define PROC_PIDLISTDYNKQUEUES 27
#define PROC_PIDDYNKQUEUE_INFO 0
#define PROC_INFO_CALL_PIDINFO 2
#define PROC_INFO_CALL_PIDFDINFO 3
#define PROC_INFO_CALL_PIDDYNKQUEUEINFO 13
'''
s=s[:pos]+decl+s[pos:]
s=s.replace('struct kevent_extinfo','struct lab_kevent_extinfo').replace('struct kevent_qos_s','struct lab_kevent_qos_s')
p.write_text(s)
