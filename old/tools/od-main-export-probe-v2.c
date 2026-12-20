extern long write(int,const void *,unsigned long);
extern int snprintf(char *,unsigned long,const char *,...);
extern void *dlsym(void *,const char *);
extern char *dlerror(void);
__attribute__((constructor)) static void probe(void){
 void *p=dlsym((void *)-2,"augmentation_check");
 const char *e=dlerror(); char b[512];
 int n=snprintf(b,sizeof(b),"ODMAIN_EXPORT_V2 default=%p error=%s\\n",p,e?e:"");
 if(n>0)(void)write(2,b,(unsigned long)n);
 p=dlsym((void *)-5,"augmentation_check"); e=dlerror();
 n=snprintf(b,sizeof(b),"ODMAIN_EXPORT_V2 main_only=%p error=%s\\n",p,e?e:"");
 if(n>0)(void)write(2,b,(unsigned long)n);
}