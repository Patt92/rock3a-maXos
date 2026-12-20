/* Materialize audited raw YAA1/AA01 OTA records on a Darwin filesystem.
 * Data is streamed. Metadata is applied in a separate pass after hard links.
 * UF_COMPRESSED is cleared: these OTA DAT blobs are expanded and contain no
 * com.apple.decmpfs xattrs. HFS+ timestamps are verified at second precision.
 */
#define _DARWIN_C_SOURCE 1
#include <sys/types.h>
#include <sys/stat.h>
#include <sys/xattr.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <limits.h>
#include <time.h>
#include <stdarg.h>

static const char *current_path="";
static unsigned char io_buf[1024*1024], compare_buf[1024*1024];
static uint64_t nrecords,nfiles,ndirs,nlinks,nbytes,ncompressed;
static void die(const char *fmt,...) {
    int saved=errno; va_list ap; fprintf(stderr,"ERROR path=%s: ",current_path);
    va_start(ap,fmt);vfprintf(stderr,fmt,ap);va_end(ap);
    fprintf(stderr," (errno=%d %s)\n",saved,strerror(saved));exit(1);
}
static uint64_t le(const unsigned char *p,size_t n) {
    uint64_t v=0;for(size_t i=0;i<n;i++)v|=(uint64_t)p[i]<<(8*i);return v;
}
static void safe_path(const char *p,int allow_empty) {
    if(!*p) {if(allow_empty)return;die("empty path");}
    if(*p=='/')die("absolute archive path");
    for(const char *s=p;;) {
        const char *e=strchr(s,'/');size_t n=e?(size_t)(e-s):strlen(s);
        if(!n||(n==1&&s[0]=='.')||(n==2&&s[0]=='.'&&s[1]=='.'))die("invalid path component");
        if(!e)break;s=e+1;
    }
}
static void parents(const char *path) {
    char tmp[PATH_MAX];if(strlen(path)>=sizeof(tmp))die("path too long");strcpy(tmp,path);
    for(char *p=tmp;*p;p++)if(*p=='/') {
        *p=0;struct stat st;
        if(lstat(tmp,&st)) {if(errno!=ENOENT||mkdir(tmp,0755))die("mkdir parent %s",tmp);}
        else if(!S_ISDIR(st.st_mode))die("parent is not a directory: %s",tmp);
        *p='/';
    }
}
static void read_exact(FILE *f,void *buf,size_t size) {
    if(size&&fread(buf,1,size,f)!=size)die("short archive read");
}
static void write_exact(int fd,const void *buf,size_t size) {
    const unsigned char *p=buf;while(size) {ssize_t n=write(fd,p,size);if(n<=0)die("file write");p+=n;size-=(size_t)n;}
}
struct blob {char key[4];uint64_t size;};
struct record {
    char path[PATH_MAX],target[PATH_MAX],type;
    uint64_t uid,gid,mode,flags,data_size;int have_data,have_mtime;
    struct timespec mtime;struct blob blobs[16];size_t nblobs;
};
static void string_field(char *dest,size_t capacity,const unsigned char *p,size_t size) {
    if(size>=capacity||memchr(p,0,size))die("invalid/oversized string");memcpy(dest,p,size);dest[size]=0;
}
static int next_record(FILE *f,off_t archive_size,struct record *r) {
    unsigned char h[65535];size_t got=fread(h,1,6,f);if(!got&&feof(f))return 0;
    if(got!=6||(memcmp(h,"YAA1",4)&&memcmp(h,"AA01",4)))die("invalid raw archive header");
    size_t size=(size_t)le(h+4,2);if(size<6)die("invalid header length");read_exact(f,h+6,size-6);
    memset(r,0,sizeof(*r));unsigned required=0;
    for(size_t p=6;p<size;) {
        if(size-p<4)die("truncated field");char key[4];memcpy(key,h+p,3);key[3]=0;char t=h[p+3];p+=4;
        size_t width=0;int blob=0,string=0;uint64_t v=0;
        if(t=='P') {if(size-p<2)die("truncated string length");width=(size_t)le(h+p,2);p+=2;string=1;}
        else switch(t) {
            case '*':break;case '1':width=1;break;case '2':width=2;break;case '4':width=4;break;case '8':width=8;break;
            case 'A':width=2;blob=1;break;case 'B':width=4;blob=1;break;case 'C':width=8;blob=1;break;
            case 'S':width=8;break;case 'T':width=12;break;
            case 'F':width=4;break;case 'G':width=20;break;case 'H':width=32;break;case 'I':width=48;break;case 'J':width=64;break;
            default:die("unsupported field subtype %c",t);
        }
        if(width>size-p)die("field exceeds header");const unsigned char *value=h+p;
        if(!string&&width<=8)v=le(value,width);
        if(!strcmp(key,"PAT")) {if(!string)die("PAT is not string");string_field(r->path,sizeof(r->path),value,width);required|=1;}
        else if(!strcmp(key,"LNK")) {if(!string)die("LNK is not string");string_field(r->target,sizeof(r->target),value,width);}
        else if(!strcmp(key,"TYP")) {r->type=(char)v;required|=2;}
        else if(!strcmp(key,"UID")) {r->uid=v;required|=4;}
        else if(!strcmp(key,"GID")) {r->gid=v;required|=8;}
        else if(!strcmp(key,"MOD")) {r->mode=v;required|=16;}
        else if(!strcmp(key,"FLG")) {r->flags=v;required|=32;}
        else if(!strcmp(key,"MTM")) {
            if(t!='S'&&t!='T')die("invalid MTM type");r->mtime.tv_sec=(time_t)(int64_t)le(value,8);
            r->mtime.tv_nsec=t=='T'?(long)le(value+8,4):0;if(r->mtime.tv_nsec>=1000000000)die("invalid MTM nanoseconds");r->have_mtime=1;
        }
        if(blob) {
            if(strcmp(key,"DAT")&&strcmp(key,"XAT"))die("unsupported blob %s",key);
            if(r->nblobs==16)die("too many blobs");strcpy(r->blobs[r->nblobs].key,key);r->blobs[r->nblobs++].size=v;
            if(!strcmp(key,"DAT")) {if(r->have_data)die("duplicate DAT");r->have_data=1;r->data_size=v;}
        }
        p+=width;
    }
    current_path=r->path;if(required!=63||!r->have_mtime)die("required metadata missing");
    if(r->type!='D'&&r->type!='F'&&r->type!='L')die("unsupported entry type %c",r->type);
    safe_path(r->path,r->type=='D');
    if(r->type=='F'&&!r->have_data)die("file missing DAT");
    if(r->type!='F'&&r->have_data)die("non-file has DAT");
    if(r->uid>UINT32_MAX||r->gid>UINT32_MAX||r->flags>UINT32_MAX||(r->mode&~07777ULL))die("metadata overflow");
    uint64_t bytes=0;for(size_t b=0;b<r->nblobs;b++) {if(UINT64_MAX-bytes<r->blobs[b].size)die("blob overflow");bytes+=r->blobs[b].size;}
    off_t at=ftello(f);if(at<0||at>archive_size||bytes>(uint64_t)(archive_size-at))die("blobs exceed archive");
    return 1;
}
static void xattrs(FILE *f,uint64_t size,int fd,const char *path,int verify) {
    if(size>16*1024*1024)die("unreasonably large XAT");unsigned char *data=malloc(size?size:1);if(!data)die("xattr allocation");read_exact(f,data,(size_t)size);
    for(size_t p=0;p<size;) {
        if(size-p<4)die("truncated xattr");size_t n=(size_t)le(data+p,4);if(n<5||n>size-p)die("invalid xattr size");
        char *name=(char *)data+p+4;char *end=memchr(name,0,n-4);if(!end)die("unterminated xattr name");
        size_t length=n-4-(size_t)(end-name)-1;unsigned char *value=(unsigned char *)end+1;
        if(!strcmp(name,"com.apple.decmpfs"))die("unexpected compressed-file xattr; requires explicit handling");
        if(verify) {
            ssize_t actual=fd>=0?fgetxattr(fd,name,NULL,0,0,0):getxattr(path,name,NULL,0,0,XATTR_NOFOLLOW);if(actual<0||(size_t)actual!=length)die("xattr size mismatch: %s",name);
            void *copy=malloc(length?length:1);if(!copy)die("xattr allocation");
            ssize_t got=fd>=0?fgetxattr(fd,name,copy,length,0,0):getxattr(path,name,copy,length,0,XATTR_NOFOLLOW);
            if(got!=actual||memcmp(copy,value,length))die("xattr value mismatch: %s",name);free(copy);
        } else if(fd>=0?fsetxattr(fd,name,value,length,0,0):setxattr(path,name,value,length,0,XATTR_NOFOLLOW))die("set xattr %s",name);
        p+=n;
    }
    free(data);
}
static void report(const char *mode,const char *archive) {
    fprintf(stderr,"%s %s records=%llu files=%llu dirs=%llu symlinks=%llu data_bytes=%llu normalized_compressed=%llu\n",mode,archive,(unsigned long long)nrecords,(unsigned long long)nfiles,(unsigned long long)ndirs,(unsigned long long)nlinks,(unsigned long long)nbytes,(unsigned long long)ncompressed);
}
static int process(const char *mode,const char *archive,const char *root,const char *prefix) {
    int extract=!strcmp(mode,"extract"),verify=!strcmp(mode,"verify");
    FILE *in=fopen(archive,"rb");if(!in)die("open archive %s",archive);struct stat ast;if(fstat(fileno(in),&ast))die("stat archive");
    if(chdir(root))die("chdir output %s",root);struct record r;
    while(next_record(in,ast.st_size,&r)) {
        if(prefix) {
            size_t length=strlen(prefix);
            if(!strcmp(r.path,prefix))r.path[0]=0;
            else if(!strncmp(r.path,prefix,length)&&r.path[length]=='/')memmove(r.path,r.path+length+1,strlen(r.path+length+1)+1);
            else {for(size_t b=0;b<r.nblobs;b++)if(fseeko(in,(off_t)r.blobs[b].size,SEEK_CUR))die("skip filtered blob");continue;}
        }
        const char *path=*r.path?r.path:".";struct stat st;int fd=-1;
        if(extract) {
            if(*r.path)parents(path);
            if(r.type=='D') {
                if(mkdir(path,0755)&&errno!=EEXIST)die("mkdir");
                if(lstat(path,&st)||!S_ISDIR(st.st_mode))die("directory conflict");
            } else if(r.type=='F') {
                if(!lstat(path,&st)&&!S_ISREG(st.st_mode))die("file conflict");
                fd=open(path,O_WRONLY|O_CREAT|O_TRUNC|O_NOFOLLOW|O_CLOEXEC,0600);if(fd<0)die("open output file");
            } else {
                if(symlink(r.target,path)) {
                    if(errno!=EEXIST)die("symlink");char link[PATH_MAX];ssize_t n=readlink(path,link,sizeof(link)-1);
                    if(n<0)die("existing symlink conflict");link[n]=0;if(strcmp(link,r.target))die("symlink target conflict");
                }
            }
        } else {
            if(lstat(path,&st))die("stat extracted path");
            if((r.type=='D'&&!S_ISDIR(st.st_mode))||(r.type=='F'&&!S_ISREG(st.st_mode))||(r.type=='L'&&!S_ISLNK(st.st_mode)))die("entry type mismatch");
            if(r.type=='F'&&(uint64_t)st.st_size!=r.data_size)die("file size mismatch");
            if(r.type!='L') {fd=open(path,O_RDONLY|O_NOFOLLOW|O_CLOEXEC);if(fd<0)die("open metadata path");}
            if(r.type=='L') {char link[PATH_MAX];ssize_t n=readlink(path,link,sizeof(link)-1);if(n<0)die("readlink");link[n]=0;if(strcmp(link,r.target))die("symlink target mismatch");}
        }
        for(size_t b=0;b<r.nblobs;b++) {
            struct blob *blob=&r.blobs[b];uint64_t left=blob->size;
            if(!strcmp(blob->key,"DAT")&&(extract||verify)) {
                while(left) {
                    size_t n=left>sizeof(io_buf)?sizeof(io_buf):(size_t)left;read_exact(in,io_buf,n);
                    if(extract)write_exact(fd,io_buf,n);
                    else {size_t done=0;while(done<n) {ssize_t got=read(fd,compare_buf+done,n-done);if(got<=0)die("short extracted file read");done+=(size_t)got;}if(memcmp(io_buf,compare_buf,n))die("file content mismatch");}
                    left-=n;nbytes+=n;
                }
            } else if(!strcmp(blob->key,"XAT")&&!extract)xattrs(in,left,fd,path,verify);
            else if(fseeko(in,(off_t)left,SEEK_CUR))die("skip blob");
        }
        uint32_t flags=(uint32_t)r.flags&~0x20U;if(r.flags&0x20)ncompressed++;
        if(!extract) {
            struct timespec times[2]={r.mtime,r.mtime};
            if(verify) {
                if(st.st_uid!=r.uid||st.st_gid!=r.gid||(st.st_mode&07777)!=(mode_t)r.mode||st.st_mtimespec.tv_sec!=r.mtime.tv_sec||st.st_flags!=flags)die("owner/mode/mtime/flags mismatch (uid=%u gid=%u mode=%o flags=%x time=%lld)",(unsigned)st.st_uid,(unsigned)st.st_gid,st.st_mode&07777,st.st_flags,(long long)st.st_mtimespec.tv_sec);
            } else if(r.type=='L') {
                if(lchown(path,(uid_t)r.uid,(gid_t)r.gid)||lchmod(path,(mode_t)r.mode)||utimensat(AT_FDCWD,path,times,AT_SYMLINK_NOFOLLOW)||lchflags(path,flags))die("apply symlink metadata");
            } else {
                if(fchown(fd,(uid_t)r.uid,(gid_t)r.gid)||fchmod(fd,(mode_t)r.mode)||futimens(fd,times)||fchflags(fd,flags))die("apply metadata");
            }
        }
        if(fd>=0&&close(fd))die("close file");nrecords++;if(r.type=='F')nfiles++;else if(r.type=='D')ndirs++;else nlinks++;
        if(nrecords%10000==0)report(mode,archive);
    }
    if(fclose(in))die("close archive");report(mode,archive);return 0;
}
static int hardlinks(const char *mode,const char *list,const char *root) {
    FILE *in=fopen(list,"r");if(!in)die("open hardlink manifest");if(chdir(root))die("chdir hardlink root");
    char *line=NULL,*target=NULL;size_t capacity=0;ssize_t n;uint64_t count=0;int verify=!strcmp(mode,"verify-links");
    while((n=getline(&line,&capacity,in))>=0) {
        while(n&&(line[n-1]=='\r'||line[n-1]=='\n'))line[--n]=0;if(!n)continue;
        current_path=line+1;safe_path(line+1,0);
        if(line[0]=='=') {free(target);target=strdup(line+1);if(!target)die("hardlink target allocation");}
        else if(line[0]=='+'&&target) {
            struct stat a,b;if(lstat(target,&a)||S_ISDIR(a.st_mode))die("hardlink source is missing/directory: %s",target);
            if(!verify) {parents(line+1);if(link(target,line+1)&&errno!=EEXIST)die("create hardlink");}
            if(lstat(line+1,&b)||a.st_dev!=b.st_dev||a.st_ino!=b.st_ino)die("hardlink inode mismatch: %s",target);count++;
        } else die("malformed hardlink manifest");
    }
    if(ferror(in))die("read hardlink manifest");free(target);free(line);fclose(in);fprintf(stderr,"%s links=%llu\n",mode,(unsigned long long)count);return 0;
}
int main(int argc,char **argv) {
    if(argc!=4&&argc!=5) {
        fprintf(stderr,"usage: yaa-materialize {extract|metadata|verify|hardlinks|verify-links} input output-root [archive-path-prefix]\n");return 2;
    }
    if(argc==5)safe_path(argv[4],0);
    if(!strcmp(argv[1],"hardlinks")||!strcmp(argv[1],"verify-links")) {if(argc!=4)return 2;return hardlinks(argv[1],argv[2],argv[3]);}
    if(strcmp(argv[1],"extract")&&strcmp(argv[1],"metadata")&&strcmp(argv[1],"verify"))return 2;
    return process(argv[1],argv[2],argv[3],argc==5?argv[4]:NULL);
}
