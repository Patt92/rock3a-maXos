#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <pthread.h>
int test_atexit(void (*)(void *),void *,void *);
void test_finalize(void *);
void ravyn_cxa_finalize_range(uintptr_t,uintptr_t);
static int values[256], n;
static void collect(void *x) { values[n++]=(int)(uintptr_t)x; }
static void nested(void *x) { collect(x); assert(test_atexit(collect,(void *)99,(void *)1)==0); }
static void *register_many(void *p) {
    for (int i=0;i<8;i++) assert(test_atexit(collect,p,(void *)3)==0);
    return NULL;
}
int main(void) {
    assert(test_atexit(NULL,NULL,NULL)==-1);
    assert(test_atexit(collect,(void *)1,(void *)1)==0);
    assert(test_atexit(collect,(void *)2,(void *)2)==0);
    assert(test_atexit(collect,(void *)3,(void *)1)==0);
    test_finalize((void *)1);assert(n==2 && values[0]==3 && values[1]==1);
    test_finalize((void *)1);assert(n==2);
    test_finalize(NULL);assert(n==3 && values[2]==2);
    n=0;assert(test_atexit(nested,(void *)4,(void *)1)==0);test_finalize((void *)1);
    assert(n==2 && values[0]==4 && values[1]==99);
    n=0;for(int i=0;i<64;i++)assert(test_atexit(collect,(void *)(uintptr_t)i,(void *)1)==0);
    assert(test_atexit(collect,NULL,NULL)==-1);test_finalize(NULL);assert(n==64 && values[0]==63 && values[63]==0);
    n=0;pthread_t threads[8];for(int i=0;i<8;i++)assert(!pthread_create(&threads[i],NULL,register_many,(void *)(uintptr_t)i));
    for(int i=0;i<8;i++)assert(!pthread_join(threads[i],NULL));test_finalize((void *)3);assert(n==64);
    n=0;assert(test_atexit(collect,(void *)7,(void *)4)==0);
    ravyn_cxa_finalize_range((uintptr_t)collect,(uintptr_t)collect+1);assert(n==1 && values[0]==7);
    test_finalize(NULL);assert(n==1);return 0;
}
