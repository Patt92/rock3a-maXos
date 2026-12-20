/* Resolve un-interposed CoreFoundation function addresses for one guest boot. */
extern long write(int, const void *, unsigned long);
extern int snprintf(char *, unsigned long, const char *, ...);
extern void *dlopen(const char *, int);
extern void *dlsym(void *, const char *);
#define RTLD_NOW 2
__attribute__((constructor)) static void resolve_cf(void) {
    void *h=dlopen("/System/Library/Frameworks/CoreFoundation.framework/Versions/A/CoreFoundation",RTLD_NOW);
    void *g=h?dlsym(h,"CFDictionaryGetValue"):0;
    void *p=h?dlsym(h,"CFDictionaryGetValueIfPresent"):0;
    void *t=h?dlsym(h,"CFGetTypeID"):0;
    void *s=h?dlsym(h,"CFStringGetCString"):0;
    char line[320]; int n=snprintf(line,sizeof(line),"ODRESOLVE cf=%p get=%p present=%p typeid=%p stringget=%p\n",h,g,p,t,s);
    if(n>0)(void)write(2,line,(unsigned long)n);
}
