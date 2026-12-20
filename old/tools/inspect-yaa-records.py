#!/usr/bin/env python3
"""Stream raw YAA/Apple Archive headers and audit metadata without extracting files."""
from pathlib import Path
from collections import Counter
import hashlib,json,struct
ROOT=Path('/mnt/build/ravynOS')
WIDTHS={'*':0,'1':1,'2':2,'4':4,'8':8,'A':2,'B':4,'C':8,'F':4,'G':20,'H':32,'I':48,'J':64,'S':8,'T':12}

def records(path,hash_data=False):
    with path.open('rb') as f:
        end=path.stat().st_size
        while f.tell()<end:
            start=f.tell(); prefix=f.read(6)
            if len(prefix)!=6 or prefix[:4] not in (b'YAA1',b'AA01'):
                raise ValueError(f'{path}:{start}: invalid record magic')
            length=struct.unpack_from('<H',prefix,4)[0]
            if length<6: raise ValueError('short header')
            header=prefix+f.read(length-6)
            if len(header)!=length: raise ValueError('truncated header')
            pos=6; fields={}; blobs=[]
            while pos<length:
                key=header[pos:pos+3].decode('ascii'); typ=chr(header[pos+3]); pos+=4
                if typ=='P':
                    count=struct.unpack_from('<H',header,pos)[0];pos+=2
                    value=header[pos:pos+count].decode('utf-8');pos+=count
                else:
                    if typ not in WIDTHS: raise ValueError(f'unsupported field type {typ}')
                    count=WIDTHS[typ]; raw=header[pos:pos+count];pos+=count
                    if len(raw)!=count:raise ValueError('truncated field')
                    if typ in '1248ABC*': value=int.from_bytes(raw,'little')
                    elif typ in 'ST': value={'seconds':int.from_bytes(raw[:8],'little',signed=True),'nanoseconds':int.from_bytes(raw[8:],'little')}
                    else:value=raw.hex()
                    if typ in 'ABC': blobs.append((key,value))
                if key in fields:raise ValueError(f'duplicate key {key}')
                fields[key]=value
            if pos!=length:raise ValueError('header boundary mismatch')
            xattrs=[]
            for key,count in blobs:
                if f.tell()+count>end:raise ValueError('blob exceeds archive')
                if key=='XAT':
                    data=f.read(count);p=0
                    while p<count:
                        size=struct.unpack_from('<I',data,p)[0]
                        if size<5 or p+size>count:raise ValueError('invalid xattr item')
                        item=data[p+4:p+size];name,sep,value=item.partition(b'\0')
                        if not sep:raise ValueError('unterminated xattr name')
                        xattrs.append({'name':name.decode('utf-8'),'size':len(value),'value_hex':value.hex()})
                        p+=size
                elif key=='DAT' and (hash_data(fields) if callable(hash_data) else hash_data):
                    digest=hashlib.md5();left=count
                    while left:
                        block=f.read(min(left,1024*1024));digest.update(block);left-=len(block)
                    fields['data_md5']=digest.hexdigest()
                else:f.seek(count,1)
            yield {'offset':start,'type':chr(fields['TYP']),'path':fields.get('PAT',''),'fields':fields,'blob_order':[k for k,v in blobs],'xattrs':xattrs}

if __name__=='__main__':
    manifest=json.loads((ROOT/'build/monterey-payload-decoded/decode-manifest.json').read_text())
    total=Counter();keys=Counter();types=Counter();bloborders=Counter();xattrs=Counter();flagcounts=Counter();shards={};compressed_samples=[];probe=[]
    for name,entry in sorted(manifest['entries'].items()):
        source=Path(entry.get('decoded_path') or Path(manifest['output'])/(name+'.aar'))
        counts=Counter()
        for r in records(source,hash_data=(name=='payload.001')):
            counts[r['type']]+=1;types[r['type']]+=1;total['records']+=1
            keys.update(r['fields'].keys());bloborders[','.join(r['blob_order'])]+=1
            total['data_bytes']+=r['fields'].get('DAT',0);total['xattr_bytes']+=r['fields'].get('XAT',0)
            xattrs.update(x['name'] for x in r['xattrs']);flags=r['fields'].get('FLG',0);flagcounts[hex(flags)]+=1
            if flags&0x20:
                has_decmpfs=any(x['name']=='com.apple.decmpfs' for x in r['xattrs'])
                total['UF_COMPRESSED_with_decmpfs' if has_decmpfs else 'UF_COMPRESSED_without_decmpfs']+=1
                if len(compressed_samples)<6:compressed_samples.append({'path':r['path'],'data_bytes':r['fields'].get('DAT',0),'xattrs':r['xattrs'],'flags':hex(flags)})
            if name=='payload.001':probe.append(r)
        shards[name]=dict(counts);print(name,dict(counts),flush=True)
    report={'totals':dict(total),'record_types':dict(types),'field_counts':dict(keys),'blob_orders':dict(bloborders),'xattr_names':dict(xattrs),'flag_counts':dict(flagcounts),'compressed_samples':compressed_samples,'shards':shards}
    (ROOT/'logs/monterey-yaa-record-audit.json').write_text(json.dumps(report,indent=2)+'\n')
    (ROOT/'logs/monterey-probe001-records.json').write_text(json.dumps(probe,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ('shards','xattr_names','compressed_samples')},indent=2))
