from pathlib import Path
import difflib,hashlib,json
r=Path('/mnt/build/ravynOS');p=r/'src/ravynos/Kernel/xnu/osfmk/ipc/mach_port.c'
s=p.read_text();w=r/'build/monterey-service-name-trace-before';w.mkdir(exist_ok=False);(w/'mach_port.c').write_text(s)
a=s.index('kern_return_t\nmach_port_construct(');b=s.index('\n/*\n *\tRoutine:\tmach_port_destruct',a);part=s[a:b]
old='\n\treturn KERN_SUCCESS;\n\ncleanup:'
new=r'''
	/*
	 * Bounded lab observation after port locks have been dropped. Metadata
	 * copy failures never change construction, policy or its return value.
	 */
	if (current_task()->bsd_info == initproc) {
		static volatile int ravyn_construct_trace_count;
		int trace_index = __sync_add_and_fetch(&ravyn_construct_trace_count, 1);
		if (trace_index <= 512) {
			char service_info[256] = { 0 };
			int metadata_error = 0;
			unsigned int domain = 0;
			if (options->flags & MPO_SERVICE_PORT) {
				user_addr_t metadata = (user_addr_t)options->reserved[0];
				if (!task_has_64Bit_addr(current_task())) {
					metadata = (user_addr_t)(uint32_t)metadata;
				}
				metadata_error = copyin(metadata, service_info,
				    sizeof(service_info));
				if (metadata_error == 0) {
					domain = (unsigned char)service_info[255];
				}
				service_info[254] = '\0';
			}
			printf("RAVYN-PORT-CONSTRUCT index=%d port=0x%x flags=0x%x "
			    "guard=0x%llx qlimit=%u metadata_error=%d domain=%u service=%s\n",
			    trace_index, *name, options->flags, (unsigned long long)context,
			    options->mpl.mpl_qlimit, metadata_error, domain, service_info);
		}
	}

	return KERN_SUCCESS;

cleanup:'''
assert old in part;part=part.replace(old,new);out=s[:a]+part+s[b:];p.write_text(out)
patch=''.join(difflib.unified_diff(s.splitlines(True),out.splitlines(True),fromfile='a/Kernel/xnu/osfmk/ipc/mach_port.c',tofile='b/Kernel/xnu/osfmk/ipc/mach_port.c'))
(r/'patches/monterey-service-name-trace.patch').write_text(patch)
sha=lambda b:hashlib.sha256(b).hexdigest()
(r/'logs/monterey-service-name-trace-source.json').write_text(json.dumps({'source':str(p),'before':str(w/'mach_port.c'),'before_sha256':sha(s.encode()),'after_sha256':sha(out.encode()),'scope':'Initproc constructor observation after unlock, max512 records. Safe copyin of supplied service metadata, no policy or return change.','runtime':'UNTESTED'},indent=2)+'\n')
print('Added bounded service-name metadata tracing after unlock.')
