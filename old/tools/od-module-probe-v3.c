/* Minimal dyld interposer for Monterey OpenDirectory dictionary lookups. */
typedef unsigned long CFTypeID;
typedef long CFIndex;
typedef const void *CFTypeRef;
typedef const void *CFStringRef;
typedef const void *CFDictionaryRef;
typedef unsigned char Boolean;
typedef struct { const void *replacement; const void *replacee; } interpose_t;
extern long write(int, const void *, unsigned long);
extern int snprintf(char *, unsigned long, const char *, ...);
extern void *dlsym(void *, const char *);
extern void *dlopen(const char *, int);
extern CFTypeID CFGetTypeID(CFTypeRef);
extern CFTypeID CFStringGetTypeID(void);
extern Boolean CFStringGetCString(CFStringRef, char *, CFIndex, unsigned int);
extern CFTypeRef CFDictionaryGetValue(CFDictionaryRef, const void *);
extern Boolean CFDictionaryGetValueIfPresent(CFDictionaryRef, const void *, const void **);
#define RTLD_NOW 2
#define UTF8_ENCODING 0x08000100U
static void *cf_handle;
static CFTypeRef (*real_get)(CFDictionaryRef, const void *);
static Boolean (*real_present)(CFDictionaryRef, const void *, const void **);
static int in_probe;
static int ready;
static unsigned long calls;
static void log_line(const char *s) { unsigned long n=0; while(s[n]) ++n; (void)write(2,s,n); }
static int eq(const char *a, const char *b) { while(*a && *a==*b){++a;++b;} return *a==*b; }
static int key_name(const void *key, char *out, unsigned long cap) {
    out[0]=0;
    if (!key || CFGetTypeID(key)!=CFStringGetTypeID()) return 0;
    return CFStringGetCString((CFStringRef)key,out,(CFIndex)cap,UTF8_ENCODING);
}
static void log_lookup(const char *api,const void *dictionary,const void *key,const void *value) {
    char keybuf[80]; char line[256];
    if (!key_name(key,keybuf,sizeof(keybuf))) return;
    if (!eq(keybuf,"modules") && !eq(keybuf,"session") && !eq(keybuf,"module") && !eq(keybuf,"node name")) return;
    int n=snprintf(line,sizeof(line),"ODPROBE %s key=%s dict=%p value=%p valueType=%lu\n",api,keybuf,dictionary,value,value?CFGetTypeID(value):0);
    if(n>0) (void)write(2,line,(unsigned long)n);
}
static CFTypeRef probe_get(CFDictionaryRef d,const void *k) {
    if (!ready || !real_get || real_get==(CFTypeRef (*)(CFDictionaryRef,const void *))probe_get) { log_line("ODPROBE_GET_NO_REAL\n"); return 0; }
    if (in_probe) return real_get(d,k);
    in_probe=1; ++calls; CFTypeRef v=real_get(d,k);
    if(calls<=128) log_lookup("GetValue",d,k,v);
    in_probe=0; return v;
}
static Boolean probe_present(CFDictionaryRef d,const void *k,const void **out) {
    if (!ready || !real_present || real_present==(Boolean (*)(CFDictionaryRef,const void *,const void **))probe_present) { log_line("ODPROBE_PRESENT_NO_REAL\n"); if(out)*out=0; return 0; }
    if(in_probe) return real_present(d,k,out);
    in_probe=1; ++calls; const void *v=0; Boolean found=real_present(d,k,&v); if(out)*out=found?v:0;
    if(calls<=128) log_lookup("GetValueIfPresent",d,k,found?v:0);
    in_probe=0; return found;
}
__attribute__((constructor)) static void probe_init(void) {
    cf_handle=dlopen("/System/Library/Frameworks/CoreFoundation.framework/Versions/A/CoreFoundation",RTLD_NOW);
    if(cf_handle) {
        real_get=(CFTypeRef (*)(CFDictionaryRef,const void *))dlsym(cf_handle,"CFDictionaryGetValue");
        real_present=(Boolean (*)(CFDictionaryRef,const void *,const void **))dlsym(cf_handle,"CFDictionaryGetValueIfPresent");
    }
    ready=1;
    char line[256]; int n=snprintf(line,sizeof(line),"ODPROBE_READY cf=%p get=%p wrapper=%p present=%p wrapper2=%p\n",cf_handle,real_get,probe_get,real_present,probe_present);
    if(n>0)(void)write(2,line,(unsigned long)n);
}
__attribute__((used,section("__DATA,__interpose"))) static const interpose_t interposers[] = {
    {(const void *)probe_get,(const void *)CFDictionaryGetValue},
    {(const void *)probe_present,(const void *)CFDictionaryGetValueIfPresent}
};
