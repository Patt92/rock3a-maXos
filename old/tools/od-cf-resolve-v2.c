/* Resolve CoreFoundation entry points without a dyld interpose table. */
extern long write(int, const void *, unsigned long);
extern int snprintf(char *, unsigned long, const char *, ...);
extern void *dlopen(const char *, int);
extern void *dlsym(void *, const char *);
#define RTLD_NOW 2
__attribute__((constructor)) static void resolve_cf(void) {
    void *h=dlopen("/System/Library/Frameworks/CoreFoundation.framework/Versions/A/CoreFoundation",RTLD_NOW);
    const char *names[]={"CFDictionaryGetValue","CFDictionaryGetValueIfPresent","CFDictionaryApplyFunction","CFDictionaryGetKeysAndValues","CFGetTypeID","CFStringGetTypeID","CFArrayGetTypeID","CFStringGetCString","CFArrayGetCount","CFArrayGetValueAtIndex"};
    void *p[10]; for(int i=0;i<10;i++) p[i]=h?dlsym(h,names[i]):0;
    char line[1024]; int n=snprintf(line,sizeof(line),"ODRESOLVE cf=%p get=%p present=%p apply=%p keys=%p typeid=%p stringtype=%p arraytype=%p stringget=%p arraycount=%p arrayvalue=%p\n",h,p[0],p[1],p[2],p[3],p[4],p[5],p[6],p[7],p[8],p[9]);
    if(n>0)(void)write(2,line,(unsigned long)n);
}
