from pathlib import Path
import shutil
r=Path('/mnt/build/ravynOS');p=r/'tools/service-stack-probe.c';w=r/'build/service-stack-probe'
for a,b in [(p,w/'service-stack-probe-v4.c'),(w/'service-stack-probe',w/'service-stack-probe-v4'),(r/'logs/service-stack-probe-build.json',w/'service-stack-probe-v4-build.json')]:shutil.copy2(a,b)
s=p.read_text().replace('#include <mach/mach.h>','#include <mach/mach.h>\n#include <mach_debug/ipc_info.h>')
point=s.index('static void print_receive_queues(')
fn=r'''
static void print_ipc_identifiers(task_t task) {
    ipc_info_space_t space;memset(&space,0,sizeof(space));
    ipc_info_name_array_t table=NULL;ipc_info_tree_name_array_t tree=NULL;
    mach_msg_type_number_t count=0,treecount=0;
    kern_return_t kr=mach_port_space_info(task,&space,&table,&count,&tree,&treecount);
    printf("STACKPROBE_IPC_INFO kr=%d entries=%u tree=%u max_examined=512 identifiers_may_be_redacted=1\n",kr,count,treecount);
    if(kr!=KERN_SUCCESS) return;
    unsigned limit=count<512?count:512,shown=0,nonzero=0;
    for(unsigned i=0;i<limit;i++) if(table[i].iin_type&MACH_PORT_TYPE_PORT_RIGHTS) {
        ++shown;nonzero+=table[i].iin_object!=0;
        printf("STACKPROBE_IPC_ENTRY name=0x%x type=0x%x object_id=0x%x urefs=%u live_snapshot=1\n",table[i].iin_name,table[i].iin_type,table[i].iin_object,table[i].iin_urefs);
    }
    printf("STACKPROBE_IPC_SUMMARY examined=%u shown=%u nonzero_ids=%u truncated=%d\n",limit,shown,nonzero,count>limit);
    if(table&&count) vm_deallocate(mach_task_self(),(vm_address_t)(uintptr_t)table,(vm_size_t)count*sizeof(*table));
    if(tree&&treecount) vm_deallocate(mach_task_self(),(vm_address_t)(uintptr_t)tree,(vm_size_t)treecount*sizeof(*tree));
}
'''
s=s[:point]+fn+s[point:];s=s.replace('    print_receive_queues(task);','    print_receive_queues(task);\n    print_ipc_identifiers(task);')
p.write_text(s)
