/* Diagnostic dyld interposer for Monterey OpenDirectory config enumeration. */
typedef unsigned long CFTypeID;
typedef long CFIndex;
typedef const void *CFTypeRef;
typedef const void *CFStringRef;
typedef const void *CFArrayRef;
typedef const void *CFDictionaryRef;
typedef unsigned char Boolean;
typedef void (*CFDictionaryApplierFunction)(const void *, const void *, void *);
typedef struct { CFDictionaryApplierFunction callback; void *context; } applier_context_t;

extern long write(int, const void *, unsigned long);
extern int snprintf(char *, unsigned long, const char *, ...);
extern void *dlsym(void *, const char *);
extern CFTypeID CFGetTypeID(CFTypeRef);
extern CFTypeID CFStringGetTypeID(void);
extern CFTypeID CFArrayGetTypeID(void);
extern Boolean CFStringGetCString(CFStringRef, char *, CFIndex, unsigned int);
extern CFTypeRef CFDictionaryGetValue(CFDictionaryRef, const void *);
extern Boolean CFDictionaryGetValueIfPresent(CFDictionaryRef, const void *, const void **);
extern void CFDictionaryApplyFunction(CFDictionaryRef, CFDictionaryApplierFunction, void *);
extern CFIndex CFArrayGetCount(CFArrayRef);
extern CFTypeRef CFArrayGetValueAtIndex(CFArrayRef, CFIndex);

#define RTLD_NEXT ((void *)-1)
#define UTF8_ENCODING 0x08000100U

typedef struct { const void *replacement; const void *replacee; } interpose_t;
static CFTypeRef (*real_dict_get)(CFDictionaryRef, const void *);
static Boolean (*real_dict_present)(CFDictionaryRef, const void *, const void **);
static void (*real_dict_apply)(CFDictionaryRef, CFDictionaryApplierFunction, void *);
static CFIndex (*real_array_count)(CFArrayRef);
static CFTypeRef (*real_array_value)(CFArrayRef, CFIndex);
static CFArrayRef watched_session_array;
static int inside_probe;

static int eq(const char *a, const char *b) {
    while (*a && *a == *b) { ++a; ++b; }
    return *a == *b;
}

static void emit_lookup(const char *api, const void *key, const void *value) {
    char key_text[96] = "<non-string>";
    char value_text[96] = "";
    CFTypeID key_type = key ? CFGetTypeID(key) : 0;
    CFTypeID string_type = CFStringGetTypeID();
    CFTypeID value_type = value ? CFGetTypeID(value) : 0;
    if (key && key_type == string_type && !CFStringGetCString((CFStringRef)key, key_text, sizeof(key_text), UTF8_ENCODING)) key_text[0] = 0;
    if (!eq(key_text, "modules") && !eq(key_text, "session") && !eq(key_text, "module") &&
        !eq(key_text, "node name") && !eq(key_text, "type") && !eq(key_text, "name")) return;
    if (value && value_type == string_type) (void)CFStringGetCString((CFStringRef)value, value_text, sizeof(value_text), UTF8_ENCODING);
    char line[320];
    int n = snprintf(line, sizeof(line), "ODPROBE %s key=%s value=%p type=%lu text=%s\n", api, key_text, value, value_type, value_text);
    if (n > 0) (void)write(2, line, (unsigned long)n);
    if (eq(key_text, "session") && value && value_type == CFArrayGetTypeID()) watched_session_array = (CFArrayRef)value;
}

static CFTypeRef probe_dict_get(CFDictionaryRef dictionary, const void *key) {
    if (!real_dict_get) real_dict_get = (CFTypeRef (*)(CFDictionaryRef, const void *))dlsym(RTLD_NEXT, "CFDictionaryGetValue");
    CFTypeRef value = real_dict_get ? real_dict_get(dictionary, key) : 0;
    if (!inside_probe && real_dict_get) { inside_probe = 1; emit_lookup("GetValue", key, value); inside_probe = 0; }
    return value;
}

static Boolean probe_dict_present(CFDictionaryRef dictionary, const void *key, const void **value) {
    if (!real_dict_present) real_dict_present = (Boolean (*)(CFDictionaryRef, const void *, const void **))dlsym(RTLD_NEXT, "CFDictionaryGetValueIfPresent");
    const void *found_value = 0;
    Boolean found = real_dict_present ? real_dict_present(dictionary, key, &found_value) : 0;
    if (value) *value = found ? found_value : 0;
    if (!inside_probe && real_dict_present) { inside_probe = 1; emit_lookup("GetValueIfPresent", key, found ? found_value : 0); inside_probe = 0; }
    return found;
}

static void probe_apply_callback(const void *key, const void *value, void *context) {
    applier_context_t *applier = (applier_context_t *)context;
    if (!inside_probe) { inside_probe = 1; emit_lookup("Apply", key, value); inside_probe = 0; }
    if (applier && applier->callback) applier->callback(key, value, applier->context);
}

static void probe_dict_apply(CFDictionaryRef dictionary, CFDictionaryApplierFunction callback, void *context) {
    if (!real_dict_apply) real_dict_apply = (void (*)(CFDictionaryRef, CFDictionaryApplierFunction, void *))dlsym(RTLD_NEXT, "CFDictionaryApplyFunction");
    if (real_dict_apply) { applier_context_t applier = { callback, context }; real_dict_apply(dictionary, probe_apply_callback, &applier); }
}

static CFIndex probe_array_count(CFArrayRef array) {
    if (!real_array_count) real_array_count = (CFIndex (*)(CFArrayRef))dlsym(RTLD_NEXT, "CFArrayGetCount");
    CFIndex count = real_array_count ? real_array_count(array) : -1;
    if (array == watched_session_array && !inside_probe) { char line[128]; int n = snprintf(line, sizeof(line), "ODPROBE SessionArray count=%ld ptr=%p\n", count, array); if (n > 0) (void)write(2, line, (unsigned long)n); }
    return count;
}

static CFTypeRef probe_array_value(CFArrayRef array, CFIndex index) {
    if (!real_array_value) real_array_value = (CFTypeRef (*)(CFArrayRef, CFIndex))dlsym(RTLD_NEXT, "CFArrayGetValueAtIndex");
    CFTypeRef value = real_array_value ? real_array_value(array, index) : 0;
    if (array == watched_session_array && !inside_probe) { char line[160]; int n = snprintf(line, sizeof(line), "ODPROBE SessionArray index=%ld value=%p type=%lu\n", index, value, value ? CFGetTypeID(value) : 0); if (n > 0) (void)write(2, line, (unsigned long)n); }
    return value;
}

__attribute__((constructor)) static void probe_init(void) {
    real_dict_get = (CFTypeRef (*)(CFDictionaryRef, const void *))dlsym(RTLD_NEXT, "CFDictionaryGetValue");
    real_dict_present = (Boolean (*)(CFDictionaryRef, const void *, const void **))dlsym(RTLD_NEXT, "CFDictionaryGetValueIfPresent");
    real_dict_apply = (void (*)(CFDictionaryRef, CFDictionaryApplierFunction, void *))dlsym(RTLD_NEXT, "CFDictionaryApplyFunction");
    real_array_count = (CFIndex (*)(CFArrayRef))dlsym(RTLD_NEXT, "CFArrayGetCount");
    real_array_value = (CFTypeRef (*)(CFArrayRef, CFIndex))dlsym(RTLD_NEXT, "CFArrayGetValueAtIndex");
    (void)write(2, "ODPROBE_READY\n", 14);
}

__attribute__((used, section("__DATA,__interpose"))) static const interpose_t interposers[] = {
    { (const void *)probe_dict_get, (const void *)CFDictionaryGetValue },
    { (const void *)probe_dict_present, (const void *)CFDictionaryGetValueIfPresent },
    { (const void *)probe_dict_apply, (const void *)CFDictionaryApplyFunction },
    { (const void *)probe_array_count, (const void *)CFArrayGetCount },
    { (const void *)probe_array_value, (const void *)CFArrayGetValueAtIndex }
};
