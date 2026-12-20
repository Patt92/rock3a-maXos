from pathlib import Path
import difflib,hashlib,json
r=Path('/mnt/build/ravynOS');p=r/'src/ravynos/Kernel/xnu/bsd/kern/mach_loader.c';ref=r/'src/apple-xnu-8020.140.41-reference/bsd/kern/mach_loader.c'
s=p.read_text();w=r/'build/monterey-protected-slice-before';w.mkdir(exist_ok=False);(w/'mach_loader.c').write_text(s)
start=s.index('static load_return_t\nunprotect_dsmos_segment(');end=s.index('\n#else   /* CONFIG_CODE_DECRYPTION */',start)
part=s[start:end]
part=part.replace('\tkern_return_t   kr;','\tkern_return_t   kr;\n\tuint64_t        slice_off;',1)
part=part.replace('\tif (file_off <= APPLE_UNPROTECTED_HEADER_SIZE &&\n\t    file_off + file_size <= APPLE_UNPROTECTED_HEADER_SIZE)', '\tslice_off = file_off - macho_offset;\n\tif (slice_off <= APPLE_UNPROTECTED_HEADER_SIZE &&\n\t    slice_off + file_size <= APPLE_UNPROTECTED_HEADER_SIZE)',1)
part=part.replace('if (file_off <= APPLE_UNPROTECTED_HEADER_SIZE)', 'if (slice_off <= APPLE_UNPROTECTED_HEADER_SIZE)',1)
old='''\t\t\tvm_map_offset_t delta;

\t\t\tdelta = APPLE_UNPROTECTED_HEADER_SIZE;
\t\t\tdelta -= file_off;
\t\t\tmap_addr += delta;
\t\t\tmap_size -= delta;'''
new='''\t\t\tuint64_t delta_file;
\t\t\tvm_map_offset_t delta_map;

\t\t\tdelta_file = (uint64_t)APPLE_UNPROTECTED_HEADER_SIZE;
\t\t\tdelta_file -= slice_off;
\t\t\tif (os_convert_overflow(delta_file, &delta_map)) {
\t\t\t\treturn LOAD_BADMACHO;
\t\t\t}
\t\t\tif (os_add_overflow(map_addr, delta_map, &map_addr)) {
\t\t\t\treturn LOAD_BADMACHO;
\t\t\t}
\t\t\tif (os_sub_overflow(map_size, delta_map, &map_size)) {
\t\t\t\treturn LOAD_BADMACHO;
\t\t\t}'''
assert old in part;part=part.replace(old,new,1)
out=s[:start]+part+s[end:];assert out!=s
p.write_text(out)
patch=''.join(difflib.unified_diff(s.splitlines(True),out.splitlines(True),fromfile='a/Kernel/xnu/bsd/kern/mach_loader.c',tofile='b/Kernel/xnu/bsd/kern/mach_loader.c'))
(r/'patches/monterey-protected-slice-offset.patch').write_text(patch)
sha=lambda b:hashlib.sha256(b).hexdigest()
report={'source':str(p),'before':str(w/'mach_loader.c'),'before_sha256':sha(s.encode()),'after_sha256':sha(out.encode()),'reference':str(ref),'reference_sha256':sha(ref.read_bytes()),'scope':'Pinned Monterey reference slice-relative header exclusion and checked map adjustment only; signing/platform checks, transform callback and protected-pager policy preserved.','runtime':'UNTESTED'}
(r/'logs/monterey-protected-slice-source.json').write_text(json.dumps(report,indent=2)+'\n');print(patch)
