import hashlib, struct, sys
p = sys.argv[1]
data = open(p, 'rb').read()
magic, cputype, cpusubtype, filetype, ncmds, sizeofcmds, flags, reserved = struct.unpack('<IIIIIIII', data[:32])
offset = 32
for i in range(ncmds):
    cmd, cmdsize = struct.unpack('<II', data[offset:offset+8])
    if cmd == 0x1d:
        dataoff, datasize = struct.unpack('<II', data[offset+8:offset+16])
        cs_data = data[dataoff:dataoff+datasize]
        csmagic, cslen, count = struct.unpack('>III', cs_data[:12])
        for j in range(count):
            blob_type, blob_off = struct.unpack('>II', cs_data[12+j*8:12+(j+1)*8])
            if blob_type == 0:
                cd_blob = cs_data[blob_off:]
                cd_magic, cd_len = struct.unpack('>II', cd_blob[:8])
                cd_bytes = cd_blob[:cd_len]
                cdhash = hashlib.sha256(cd_bytes).digest()[:20]
                print('cdhash:', cdhash.hex())
                print('c_bytes:', ', '.join(f'0x{b:02x}' for b in cdhash))
    offset += cmdsize
