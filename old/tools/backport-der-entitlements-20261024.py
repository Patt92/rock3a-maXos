from pathlib import Path
import difflib, hashlib, json, shutil

r=Path('/mnt/build/ravynOS'); w=Path('/mnt/c/Users/Whoever/Documents/ravynOS')
root=r/'src/ravynos/Kernel/xnu'
before=r/'build/monterey-der-entitlements-before-20261024'
files=['bsd/sys/codesign.h','osfmk/kern/cs_blobs.h','bsd/kern/kern_proc.c','bsd/kern/ubc_subr.c']
assert not before.exists(), 'preserve the original checkpoint'
for name in files:
    dst=before/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dst)

def edit(name,old,new):
    path=root/name;s=path.read_text();assert s.count(old)==1,(name,old[:80],s.count(old));path.write_text(s.replace(old,new))

edit(files[0],'#define CS_OPS_CLEAR_LV     15  /* clear the library validation flag */',
     '#define CS_OPS_CLEAR_LV     15  /* clear the library validation flag */\n#define CS_OPS_DER_ENTITLEMENTS_BLOB 16 /* get signed DER entitlements blob */')
edit(files[0],'int             csblob_get_entitlements(struct cs_blob *, void **, size_t *);',
     'int             csblob_get_entitlements(struct cs_blob *, void **, size_t *);\nint             csblob_get_der_entitlements(struct cs_blob *, void **, size_t *);')
edit(files[1],'\tCSMAGIC_EMBEDDED_ENTITLEMENTS = 0xfade7171,     /* embedded entitlements */',
     '\tCSMAGIC_EMBEDDED_ENTITLEMENTS = 0xfade7171,     /* embedded entitlements */\n\tCSMAGIC_EMBEDDED_DER_ENTITLEMENTS = 0xfade7172, /* DER encoded entitlements */')
edit(files[1],'\tCSSLOT_ENTITLEMENTS = 5,','\tCSSLOT_ENTITLEMENTS = 5,\n\tCSSLOT_DER_ENTITLEMENTS = 7,')
edit(files[2],'\tcase CS_OPS_ENTITLEMENTS_BLOB:\n\tcase CS_OPS_IDENTITY:',
     '\tcase CS_OPS_ENTITLEMENTS_BLOB:\n\tcase CS_OPS_DER_ENTITLEMENTS_BLOB:\n\tcase CS_OPS_IDENTITY:')
edit(files[2],'\tcase CS_OPS_MARKRESTRICT:\n\t\tproc_lock(pt);', '''\tcase CS_OPS_DER_ENTITLEMENTS_BLOB: {
\t\tvoid *start;
\t\tsize_t length;
\t\tstruct cs_blob *blob;

\t\t/* Keep the existing audit-token, MAC and process-validity checks. */
\t\tproc_lock(pt);
\t\tif ((pt->p_csflags & (CS_VALID | CS_DEBUGGED)) == 0) {
\t\t\tproc_unlock(pt);
\t\t\terror = EINVAL;
\t\t\tbreak;
\t\t}
\t\tblob = csproc_get_blob(pt);
\t\tproc_unlock(pt);
\t\tif (blob == NULL) {
\t\t\terror = EBADEXEC;
\t\t\tbreak;
\t\t}
\t\terror = csblob_get_der_entitlements(blob, &start, &length);
\t\tif (error == 0) {
\t\t\terror = csops_copy_token(start, length, usize, uaddr);
\t\t}
\t\tbreak;
\t}
\tcase CS_OPS_MARKRESTRICT:
\t\tproc_lock(pt);''')

path=root/files[3];s=path.read_text()
# Do not add fields to cs_blob: the legacy AMFI and KEXT structure layout stays
# intact. Find the DER subblob in the already bounds-validated signature.
begin=s.index('int\ncsblob_get_entitlements(')
end=s.index('\n/*\n * CODESIGNING',begin)
getter=s[begin:end].replace('csblob_get_entitlements(', 'csblob_get_der_entitlements(')
getter=getter.replace('entitlements = csblob->csb_entitlements_blob;',
    'entitlements = csblob_find_blob(csblob, CSSLOT_DER_ENTITLEMENTS,\n\t\t    CSMAGIC_EMBEDDED_DER_ENTITLEMENTS);')
getter=getter.replace('CSSLOT_ENTITLEMENTS)', 'CSSLOT_DER_ENTITLEMENTS)')
s=s[:end]+'\n/* Monterey read-only ABI; validate the DER blob against signed slot 7. */\n'+getter+s[end:]
old='\t\tconst CS_CodeDirectory *best_cd = NULL;'
assert s.count(old)==1
s=s.replace(old,old+'\n\t\tconst CS_GenericBlob *der_entitlements = NULL;')
old='\t\t\t\t*rentitlements = subBlob;\n\t\t\t}'
assert s.count(old)==1
s=s.replace(old,'''\t\t\t\t*rentitlements = subBlob;
\t\t\t} else if (type == CSSLOT_DER_ENTITLEMENTS) {
\t\t\t\tif (ntohl(subBlob->magic) != CSMAGIC_EMBEDDED_DER_ENTITLEMENTS ||
\t\t\t\t    der_entitlements != NULL) {
\t\t\t\t\treturn EBADEXEC;
\t\t\t\t}
\t\t\t\tder_entitlements = subBlob;
\t\t\t}''')
# Reconstitution otherwise discards all special blobs except XML entitlements.
# Preserve DER too, including DER-only signatures and page-hash conversion.
begin=s.index('static int\nubc_cs_reconstitute_code_signature(')
end=s.index('\nstatic int\nubc_cs_convert_to_multilevel_hash',begin)
f=s[begin:end]
f=f.replace('\tconst CS_GenericBlob *entitlements;', '\tconst CS_GenericBlob *entitlements, *der_entitlements;')
f=f.replace('\told_cd = blob->csb_cd;', '''\told_cd = blob->csb_cd;
\tder_entitlements = csblob_find_blob_bytes((const uint8_t *)blob->csb_mem_kaddr,
\t    blob->csb_mem_size, CSSLOT_DER_ENTITLEMENTS, CSMAGIC_EMBEDDED_DER_ENTITLEMENTS);''')
old='\n\tkr = ubc_cs_blob_allocate(&new_blob_addr, &new_blob_size);'
assert f.count(old)==1
f=f.replace(old,'''\n\tif (der_entitlements) {
\t\tnew_blob_size += sizeof(CS_BlobIndex) + ntohl(der_entitlements->length);
\t}
'''+old)
a=f.index('\tif (blob->csb_entitlements_blob) {',f.index('new_superblob->length'))
b=f.index('\n\tif (optional_new_cd_size == 0)',a)
f=f[:a]+'''\tif (blob->csb_entitlements_blob || der_entitlements) {
\t\tuint32_t count = 1 + (blob->csb_entitlements_blob != NULL) + (der_entitlements != NULL);
\t\tvm_size_t cd_offset = sizeof(CS_SuperBlob) + count * sizeof(CS_BlobIndex);
\t\tvm_size_t offset = cd_offset + new_cdsize;
\t\tuint32_t index = 1;
\t\tnew_superblob->count = htonl(count);
\t\tnew_superblob->index[0].type = htonl(CSSLOT_CODEDIRECTORY);
\t\tnew_superblob->index[0].offset = htonl((uint32_t)cd_offset);
\t\tif (blob->csb_entitlements_blob) {
\t\t\tvm_size_t size = ntohl(blob->csb_entitlements_blob->length);
\t\t\tnew_superblob->index[index].type = htonl(CSSLOT_ENTITLEMENTS);
\t\t\tnew_superblob->index[index++].offset = htonl((uint32_t)offset);
\t\t\tmemcpy((void *)(new_blob_addr + offset), blob->csb_entitlements_blob, size);
\t\t\toffset += size;
\t\t}
\t\tif (der_entitlements) {
\t\t\tnew_superblob->index[index].type = htonl(CSSLOT_DER_ENTITLEMENTS);
\t\t\tnew_superblob->index[index].offset = htonl((uint32_t)offset);
\t\t\tmemcpy((void *)(new_blob_addr + offset), der_entitlements, ntohl(der_entitlements->length));
\t\t}
\t\tnew_cd = (CS_CodeDirectory *)(new_blob_addr + cd_offset);
\t} else {
\t\tnew_cd = (CS_CodeDirectory *)new_blob_addr;
\t}
''' +f[b:]
s=s[:begin]+f+s[end:];path.write_text(s)
patch=''
for name in files:
    patch+=''.join(difflib.unified_diff((before/name).read_text().splitlines(True),(root/name).read_text().splitlines(True),fromfile='a/Kernel/xnu/'+name,tofile='b/Kernel/xnu/'+name))
for base in (r,w):
    (base/'patches/monterey-der-entitlements-20261024.patch').write_text(patch)
print('patched',files,'patch_sha256='+hashlib.sha256(patch.encode()).hexdigest())
