import json,pathlib,collections,re,hashlib
r=pathlib.Path('/mnt/build/ravynOS')
d=json.loads((r/'logs/monterey-allocator-donor-audit-raw.json').read_text())
ref=r/'src/apple-xnu-8020.140.41-reference'
sources=[]
for p,a,b in [('osfmk/kern/kalloc.h',282,296),('osfmk/kern/kalloc.h',316,323),('osfmk/kern/kalloc.h',414,430),('osfmk/kern/kalloc.h',834,844),('osfmk/kern/kalloc.h',1198,1206),('iokit/Kernel/IOLib.cpp',1173,1273),('osfmk/kern/kalloc.c',1868,1895),('osfmk/kern/kalloc.c',1910,1924),('osfmk/kern/kalloc.c',2222,2242),('osfmk/kern/kalloc.c',2426,2441),('osfmk/kern/kalloc.c',2535,2553),('osfmk/kern/kalloc.c',1730,1775),('osfmk/kern/zalloc.h',242,248),('osfmk/kern/zalloc.h',287,291)]:
 f=ref/p;lines=f.read_text().splitlines()
 sources.append(dict(path=str(f),sha256=hashlib.sha256(f.read_bytes()).hexdigest(),first=a,last=b,text='\n'.join(lines[a-1:b])))
d['reference_source_evidence']=sources
d['descriptor_layouts']={
 'fixed':{'size':64,'zone':0,'stats':8,'name':16,'next':24,'signature':32,'flags':40,'size_field':44,'unused1':48,'unused2':56},
 'variable':{'size':80,'version':0,'header_size':2,'type_size':4,'stats':8,'name':16,'next':24,'heap_start':32,'zones':34,'zones_count':20,'header_signature':56,'type_signature':64,'flags':72},
 'reference_flags':{'KT_SHARED_ACCT':4,'KT_DATA_ONLY':8,'KT_VM':16,'KT_CHANGED':32,'KT_CHANGED2':64,'KT_PTR_ARRAY':128,'KT_SLID':16384,'KT_PROCESSED':32768},
 'fixed_size_mask':'0x00ffffff'
}
d['summary']={
 'fixed_count':len(d['fixed_descriptors']),
 'variable_count':len(d['variable_descriptors']),
 'fixed_sizes':sorted(set(x['size'] for x in d['fixed_descriptors'])),
 'fixed_flags':dict(collections.Counter(x['flags'] for x in d['fixed_descriptors'])),
 'variable_flags':dict(collections.Counter(x['flags'] for x in d['variable_descriptors'])),
 'callsite_counts':dict(collections.Counter(x['instruction'].split()[-1] for x in d['calls'])),
 'all_on_disk_fixed_zone_stats_next_zero':all(not any(x[k] for k in ['zone','stats','next']) for x in d['fixed_descriptors']),
 'all_on_disk_variable_backend_fields_zero':all(not any(x[k] for k in ['stats','next','heap_start']) and not int(x['zones'],16) for x in d['variable_descriptors']),
 'all_descriptors_unprocessed_on_disk':all(not(int(x['flags'],16)&0x8000) for x in d['fixed_descriptors']+d['variable_descriptors'])
}
d['zone_calls']=[
 {'call_address':'0x9e9e','name':'sandbox.syscallmasks','size':'ceil(max(nsysent,mach_trap_count,mach_kobj_count)/8)','flags':'0x02800000','creation_id':3,'return_storage':'16-bit AX -> syscallmask_zone'},
 {'call_address':'0x9ece','name':'sandbox.profiles','size':136,'flags':'0x02800000','creation_id':1,'return_storage':'16-bit AX -> profile_zone'},
 {'call_address':'0x9f08','name':'sandbox.sandboxes','size':80,'flags':'0x02800000','creation_id':0,'return_storage':'16-bit AX -> sandbox_zone'}
]
d['observations']=[
 'All83 descriptors have KT_PROCESSED clear in the exact raw donor; no preassigned runtime zone metadata is shipped.',
 'Fixed descriptors are 64B and their kt_size values are plain16..176 with no high index bits on disk.',
 'Variable descriptors are80B KT_V1, header_size0, type sizes8/16/24; IOMallocTypeVarImpl and frees receive byte lengths.',
 'Distinct allocation and free descriptors describe the same type. Names may differ between site.struct type and site.typeof(*pointer).',
 'Donor bsddev_cache multiply at0x2417..2449 detects overflow/signbit and substitutes1<<63 before calling IOMallocTypeVarImpl.',
 'Only3 direct zone_create_ro imports calls were found in full text disassembly. No direct creation_id2 call is present.',
 'zone_create_ro result is a16bit zone ID, not zone_t pointer.'
]
d['reference_semantics']=[
 'IOMallocTypeImpl: Z_WAITOK|Z_ZERO and Z_NOFAIL unless IOMallocType_from_vm; all donor fixed descriptors haveKT_CHANGED set andKT_VM clear =>no-fail small allocation semantics.',
 'IOMallocTypeImpl/IOFreeTypeImpl explicitly use external alloc/free because descriptors can be unprocessed at boot. zoneNULL falls back to KHEAP_DEFAULT with masked size.',
 'IOMallocTypeVarImpl uses Z_WAITOK|Z_ZERO without Z_NOFAIL. Already-computed byte size goes directly into kalloc_ext; it does not enforce divisibility by descriptor element size.',
 'Var heap selection redirects KT_DATA_ONLY to KHEAP_DATA_BUFFERS first; KT_PROCESSED selects KHEAP_KT_VAR; otherwise default heap.',
 'IOMallocData uses KHEAP_DATA_BUFFERS with Z_WAITOK and without Z_ZERO. IOFreeData returns allocation to same data heap.',
 'size0 follows smallest zone selection; no unconditional NULL special case. Var alloc can returnNULL onfailure.',
 'NULLfree is no-op before absurd-size rejection; nonNULLfree with absurd size panics. Normal free checks real zone ownership and bounds.',
 'kt_size mul/add overflow or highbit saturates to1<<63. kalloc_large rejects sizes exceeding pointer significant bits beforeVM, preventing wraparound/page rounding.',
 'Fixed typed free can use a distinct compatible descriptor, so descriptor pointer equality would break genuine donor operations.'
]
d['limitations']=[
 'Static donor and pinned reference analysis only; no allocation execution, OOM, or runtime descriptor scan observed.',
 'All on-disk pointers are unslid virtual addresses; loader relocations/boot-time scanning may modify them at runtime.',
 'Descriptor names/signatures are audit evidence, not proof of complete semantic type identity or a safe dynamic grouping algorithm.',
 'A legacy implementation must not claim modern KHEAP/VM range hardening parity merely because API calls succeed.',
 'No REA active session was opened to avoid contention with concurrent donor investigator; llvm-objdump and explicit raw Mach-O parsing provide independent static evidence.',
 'Direct-call inventory does not exclude indirect calls; nonzero descriptor section entries need not all execute.'
]
out=r/'logs/monterey-allocator-donor-audit.json';out.write_text(json.dumps(d,indent=2))
md=['# Exact Monterey Sandbox allocator audit','',f"Artifact: {d['artifact']}",f"SHA-256: {d['sha256']}",'', 'Static raw Mach-O parsing and full llvm-objdump disassembly. No source or VM changed.','', '## Findings','']
md += ['- '+x for x in d['observations']]
md += ['', '## ABI and semantics','']
md += ['- '+x for x in d['reference_semantics']]
md += ['', 'Fixed64B offsets: zone0, stats8, name16, next24, signature32, flags40, size44, unused48/56. Mask fixed size with0x00ffffff.','Variable80B offsets: version0u16, header2u16, elem4u32, stats8, name16, next24, heap32u16,20 zone bytes34..53, header signature56, type signature64, flags72.','', 'Flags:0x64=SHARED_ACCT|CHANGED|CHANGED2;0x6c addsDATA_ONLY;0xe4 addsPTR_ARRAY. KT_VM0x10,KT_PROCESSED0x8000 are clear throughout this donor.','', '## Descriptor inventory','',f"Fixed: {d['summary']['fixed_count']}; variable: {d['summary']['variable_count']}. Fixed sizes: {d['summary']['fixed_sizes']}.",f"Direct call inventory: {d['summary']['callsite_counts']}.",'', '| Address | Bytes | Flags | Signature | Name |','|---|---:|---|---|---|']
md += [f"| {x['address']} | {x['size']} | {x['flags']} | {x['signature']} | {x['name']} |" for x in d['fixed_descriptors']]
md += ['', '| Address | Header/element | Flags | Type signature | Name |','|---|---|---|---|---|']
md += [f"| {x['address']} | {x['header_size']}/{x['element_size']} | {x['flags']} | {x['type_signature']} | {x['name']} |" for x in d['variable_descriptors']]
md += ['', '## Sources and limitations','', 'Full raw bytes, all94 callsite contexts, exact structure layouts and pinned reference excerpts are retained in monterey-allocator-donor-audit.json. Full disassembly retained in monterey-allocator-donor-objdump.txt. Parser: tools/audit-monterey-allocator-donor.py.','']
md += ['- '+x for x in d['limitations']]
(r/'logs/monterey-allocator-donor-audit.md').write_text('\n'.join(md)+'\n')
print(json.dumps(d['summary'],indent=2)); print(out)
