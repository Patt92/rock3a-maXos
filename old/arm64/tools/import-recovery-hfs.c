#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <hfs/hfsplus.h>
#include <hfs/hfslib.h>
#include <common.h>
#include <abstractfile.h>
char endianness;
static _Noreturn void die(const char *why,const char *path) { fprintf(stderr,"%s: %s\n",why,path);exit(1); }
int main(int argc,char **argv) {
 if(argc!=4) return 2;
 uint16_t probe=1;endianness=*(uint8_t*)&probe?IS_LITTLE_ENDIAN:IS_BIG_ENDIAN;
 io_func *io=openFlatFile(argv[1]);if(!io)die("open image",argv[1]);
 Volume *v=openVolume(io);if(!v)die("open volume",argv[1]);
 FILE *manifest=fopen(argv[3],"r");if(!manifest)die("open manifest",argv[3]);
 char *line=NULL;size_t cap=0;unsigned count=0;
 while(getline(&line,&cap,manifest)>0) {
  line[strcspn(line,"\n")]=0;char *cursor=line,*field[9];
  for(int i=0;i<9;i++){field[i]=strsep(&cursor,"\t");if(!field[i])die("manifest fields",line);}
  char type=field[0][0];unsigned mode=strtoul(field[1],0,8);
  uint32_t uid=strtoul(field[2],0,10),gid=strtoul(field[3],0,10),flags=strtoul(field[4],0,16),date=strtoul(field[5],0,10);
  const char *path=field[6],*src=field[7],*target=field[8];char *absolute=NULL;
  if(path[0]!='/'||strstr(path,"/../")||strstr(path,"/./"))die("unsafe destination",path);
  if(type=='d') { if(!newFolder(path,v))die("newFolder",path); }
  else if(type=='f') {
   if(asprintf(&absolute,"%s/%s",argv[2],src)<0)die("alloc",path);
   struct stat st;if(lstat(absolute,&st)||!S_ISREG(st.st_mode))die("not regular source",absolute);
   FILE *input=fopen(absolute,"rb");if(!input)die("open payload",absolute);
   AbstractFile *in=createAbstractFileFromFile(input);if(!in||!add_hfs(v,in,path))die("add_hfs",path);
  } else if(type=='l') {if(!makeSymlink(path,target,v))die("symlink",path);}
  else if(type!='m') die("unknown kind",path);
  HFSPlusCatalogRecord *rec=getRecordFromPath3(path,v,NULL,NULL,TRUE,FALSE,kHFSRootFolderID);
  if(!rec)die("lookup",path);
  HFSPlusBSDInfo *perm;
  if(rec->recordType==kHFSPlusFolderRecord) {
   HFSPlusCatalogFolder *d=(void*)rec;perm=&d->permissions;
   d->createDate=d->contentModDate=d->attributeModDate=d->accessDate=date;
   if(flags&0x8000)d->userInfo.finderFlags|=kIsInvisible;
  } else if(rec->recordType==kHFSPlusFileRecord) {
   HFSPlusCatalogFile *d=(void*)rec;perm=&d->permissions;
   d->createDate=d->contentModDate=d->attributeModDate=d->accessDate=date;
   if(flags&0x8000)d->userInfo.finderFlags|=kIsInvisible;
  } else die("record type",path);
  perm->fileMode=mode;perm->ownerID=uid;perm->groupID=gid;
  perm->ownerFlags=flags&0xff;perm->adminFlags=(flags>>16)&0xff;
  if(!updateCatalog(v,rec))die("update metadata",path);
  free(rec);free(absolute);count++;
  if(count%1000==0){printf("Imported %u\n",count);fflush(stdout);}
 }
 free(line);fclose(manifest);closeVolume(v);io->close(io);
 printf("COMPLETE records=%u\n",count);return 0;
}
