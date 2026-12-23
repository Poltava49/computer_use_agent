#ifndef CUA_PROBE_FAKE_H
#define CUA_PROBE_FAKE_H
/* Included only by the fault driver after the real orchestration translation unit.
 * No production function table or real API fallback exists in this build. */
static int fake_next_fd, fake_close_count, fake_mach_releases;
static int fake_cf_releases, fake_kills, fake_waits, fake_actions_destroyed;
static int fake_release_failure, fake_wait_failure;
static int fake_pipe_calls, fake_pipe_failure, fake_short_frame, fake_read_calls;
static int fake_close_failure, fake_full_requirement, fake_partial_static, fake_action_failure;
static int fake_ref_counts[7];
static int fake_missing_event;
static int fake_closed[128];
static kern_return_t fake_allocate(ipc_space_t task, mach_port_right_t kind,
                                   mach_port_name_t *port) {
    (void)task; (void)kind; *port = 71; return KERN_SUCCESS;
}
static kern_return_t fake_insert(ipc_space_t task, mach_port_name_t port,
                                 mach_port_t right, mach_msg_type_name_t kind) {
    (void)task; (void)port; (void)right; (void)kind; return KERN_FAILURE;
}
static kern_return_t fake_mod_refs(ipc_space_t task, mach_port_name_t port,
                                   mach_port_right_t kind, mach_port_delta_t delta) {
    (void)task;
    assert(port == 71 && kind == MACH_PORT_RIGHT_RECEIVE && delta == -1);
    ++fake_mach_releases; return KERN_SUCCESS;
}
static int fake_clock(clockid_t clock, struct timespec *out) {
    (void)clock; out->tv_sec = 10; out->tv_nsec = 0; return 0;
}
static CFURLRef fake_url(CFAllocatorRef a, const UInt8 *bytes, CFIndex n, Boolean dir) {
    (void)a; (void)bytes; (void)n; (void)dir; return (CFURLRef)(uintptr_t)101;
}
static OSStatus fake_static(CFURLRef url, SecCSFlags flags, SecStaticCodeRef *out) {
    (void)flags; assert((uintptr_t)url == 101);
    *out = (fake_partial_static || fake_full_requirement) ? (SecStaticCodeRef)(uintptr_t)202 : NULL;
    return fake_full_requirement ? errSecSuccess : errSecParam;
}
static int fake_release(const CuaAPI *api, CFTypeRef ref) {
    (void)api;
    uintptr_t value = (uintptr_t)ref;
    assert(value >= 101 && value <= 505 && value % 101 == 0);
    ++fake_ref_counts[value / 101];
    ++fake_cf_releases; return !fake_release_failure;
}
static OSStatus fake_signing(SecStaticCodeRef code, SecCSFlags flags, CFDictionaryRef *out) {
    (void)flags; assert((uintptr_t)code == 202); *out = (CFDictionaryRef)(uintptr_t)303;
    return errSecSuccess;
}
static const void *fake_dictionary_value(CFDictionaryRef dict, const void *key) {
    (void)key; assert((uintptr_t)dict == 303); return (CFDataRef)(uintptr_t)606;
}
static CFTypeID fake_type_id(CFTypeRef ref) { (void)ref; return 10; }
static CFTypeID fake_data_type(void) { return 10; }
static CFIndex fake_data_length(CFDataRef data) { (void)data; return 20; }
static const UInt8 *fake_data_bytes(CFDataRef data) {
    (void)data; static const UInt8 value[20] = {0}; return value;
}
static CFStringRef fake_string(CFAllocatorRef a, const char *text, CFStringEncoding encoding) {
    (void)a; (void)encoding;
    assert(strncmp(text, "cdhash H\"", 9) == 0 && strlen(text) == 50);
    return (CFStringRef)(uintptr_t)404;
}
static OSStatus fake_requirement_error(CFStringRef text, SecCSFlags flags, SecRequirementRef *out) {
    (void)flags; assert((uintptr_t)text == 404); *out = (SecRequirementRef)(uintptr_t)505;
    return errSecParam;
}
static int fake_pipe(int out[2]) {
    ++fake_pipe_calls;
    if (fake_pipe_calls == fake_pipe_failure) { errno = EMFILE; return -1; }
    out[0] = ++fake_next_fd; out[1] = ++fake_next_fd; return 0;
}
static int fake_fcntl(int fd, int operation, ...) {
    assert(fd >= 11 && operation == F_DUPFD_CLOEXEC); return fd + 40;
}
static int fake_close(int fd) {
    assert(fd > 4 && fd < 128 && !fake_closed[fd]);
    fake_closed[fd] = 1; ++fake_close_count;
    if (fd == fake_close_failure) { errno = EIO; return -1; }
    return 0;
}
static int fake_open(const char *path, int flags, ...) {
    (void)flags; assert(strcmp(path, "/dev/null") == 0); return 81;
}
static int fake_action_init(posix_spawn_file_actions_t *actions) { (void)actions; return fake_action_failure; }
static int fake_action_destroy(posix_spawn_file_actions_t *actions) {
    (void)actions; ++fake_actions_destroyed; return 0;
}
static int fake_attr_init(posix_spawnattr_t *attr) { (void)attr; return 0; }
static int fake_attr_destroy(posix_spawnattr_t *attr) { (void)attr; return 0; }
static int fake_attr_flags(posix_spawnattr_t *attr, short flags) {
    (void)attr; assert(flags == POSIX_SPAWN_CLOEXEC_DEFAULT); return 0;
}
static int fake_dup(posix_spawn_file_actions_t *actions, int from, int to) {
    (void)actions; assert(from >= 5 && to >= 0 && to <= 4); return 0;
}
static int fake_spawn(pid_t *pid, const char *path,
    const posix_spawn_file_actions_t *actions, const posix_spawnattr_t *attr,
    char *const argv[], char *const env[]) {
    (void)actions; assert(attr);
    assert(strcmp(path, "/private/test/A") == 0 && argv && env);
    *pid = 99; return 0;
}
static int fake_poll(struct pollfd *fds, nfds_t n, int timeout) {
    assert(n == 1 && timeout > 0); fds[0].revents = POLLIN; return 1;
}
static ssize_t fake_read(int fd, void *out, size_t count) {
    (void)fd; const unsigned char ready[8] = {CUA_READY0,0,0,0,0,0,0,1};
    ++fake_read_calls;
    if (fake_short_frame) {
        if (fake_read_calls == 1) { assert(count == 8); memcpy(out, ready, 4); return 4; }
        assert(count == 4); return 0;
    }
    assert(count == 8); memcpy(out, ready, 8); return 8;
}
static int fake_kqueue(void) { return 82; }
static int fake_kevent(int fd, const struct kevent *changes, int nchanges,
    struct kevent *events, int nevents, const struct timespec *timeout) {
    (void)timeout;
    if (fake_missing_event) {
        assert(fd == 82 && !changes && nchanges == 0 && events && nevents == 1);
        return 0;
    }
    assert(fd == 82 && changes && nchanges == 1 && events && nevents == 1);
    events[0] = changes[0]; events[0].flags = EV_ERROR; events[0].data = EPERM;
    return 1;
}
static int fake_kill(pid_t pid, int sig) { assert(pid == 99 && sig == SIGKILL); ++fake_kills; return 0; }
static pid_t fake_waitpid(pid_t pid, int *out, int options) {
    assert(pid == 99 && options == 0); ++fake_waits;
    if (fake_wait_failure) { errno = ECHILD; return -1; }
    *out = 0; return pid;
}
static int fake_waitid_lost(idtype_t kind, id_t pid, siginfo_t *out, int flags) {
    (void)out;
    assert(kind == P_PID && pid == 99 && flags == (WEXITED | WNOHANG | WNOWAIT));
    errno = ECHILD; return -1;
}
static void *fake_calloc(size_t count, size_t size) { (void)count; (void)size; return NULL; }
static CuaAPI fake_api(void) {
    /* Zero means unavailable, never "call the real API". Cases install only the
       typed operations their deliberately bounded path may reach. */
    CuaAPI api = {0};
    api.clock_gettime = fake_clock;
    api.mach_port_allocate = fake_allocate; api.mach_port_insert_right = fake_insert;
    api.mach_port_mod_refs = fake_mod_refs; api.release_cf = fake_release;
    api.CFURLCreateFromFileSystemRepresentation = fake_url;
    api.SecStaticCodeCreateWithPath = fake_static;
    api.SecCodeCopySigningInformation = fake_signing;
    api.CFDictionaryGetValue = fake_dictionary_value; api.CFGetTypeID = fake_type_id;
    api.CFDataGetTypeID = fake_data_type; api.CFDataGetLength = fake_data_length;
    api.CFDataGetBytePtr = fake_data_bytes; api.CFStringCreateWithCString = fake_string;
    api.SecRequirementCreateWithString = fake_requirement_error;
    api.pipe = fake_pipe; api.fcntl = fake_fcntl; api.close = fake_close;
    api.open = fake_open; api.posix_spawn_file_actions_init = fake_action_init;
    api.posix_spawn_file_actions_destroy = fake_action_destroy;
    api.posix_spawn_file_actions_adddup2 = fake_dup; api.posix_spawn = fake_spawn;
    api.posix_spawnattr_init = fake_attr_init; api.posix_spawnattr_destroy = fake_attr_destroy;
    api.posix_spawnattr_setflags = fake_attr_flags;
    api.poll = fake_poll; api.read = fake_read; api.kqueue = fake_kqueue;
    api.kevent = fake_kevent; api.kill = fake_kill; api.waitpid = fake_waitpid;
    api.calloc = fake_calloc; api.waitid = fake_waitid_lost;
    return api;
}
static void reset_fakes(void) {
    fake_next_fd = 10; fake_close_count = fake_mach_releases = fake_cf_releases = 0;
    fake_kills = fake_waits = fake_actions_destroyed = 0;
    fake_release_failure = fake_wait_failure = 0;
    fake_pipe_calls = fake_pipe_failure = fake_short_frame = fake_read_calls = 0;
    fake_close_failure = fake_full_requirement = fake_partial_static = fake_action_failure = 0;
    fake_missing_event = 0;
    memset(fake_ref_counts, 0, sizeof fake_ref_counts);
    memset(fake_closed, 0, sizeof fake_closed);
}

/* Loader fakes: all symbols are synthetic and correctly typed. */
static int loader_opens, loader_closes, loader_symbols, loader_fail_open;
static int loader_fail_symbol, loader_alias, loader_close_failure, loader_null_value;
static int loader_close_trace[2], loader_cf_releases_at_close, loader_mutate_environment;
static char *loader_extra_environment[] = {"PATH=/usr/bin:/bin", "LANG=C", "LC_ALL=C", "TZ=UTC", "EXTRA=blocked", NULL};
static CFStringRef loader_unique_value = (CFStringRef)(uintptr_t)707;
static CFStringRef loader_audit_value = (CFStringRef)(uintptr_t)808;
static const CFDictionaryKeyCallBacks loader_keys = {0};
static const CFDictionaryValueCallBacks loader_values = {0};
static void loader_release_void(CFTypeRef ref) { (void)ref; }
static CFDataRef loader_data(CFAllocatorRef a, const UInt8 *p, CFIndex n) {
    (void)a; (void)p; (void)n; return NULL;
}
static CFDictionaryRef loader_dictionary(CFAllocatorRef a, const void **keys,
    const void **values, CFIndex count, const CFDictionaryKeyCallBacks *k,
    const CFDictionaryValueCallBacks *v) {
    (void)a; (void)keys; (void)values; (void)count; (void)k; (void)v; return NULL;
}
static OSStatus loader_static_check(SecStaticCodeRef c, SecCSFlags f, SecRequirementRef r) {
    (void)c; (void)f; (void)r; return errSecParam;
}
static OSStatus loader_self(SecCSFlags flags, SecCodeRef *out) {
    (void)flags; *out = NULL; return errSecParam;
}
static OSStatus loader_guest(SecCodeRef h, CFDictionaryRef d, SecCSFlags f, SecCodeRef *out) {
    (void)h; (void)d; (void)f; *out = NULL; return errSecParam;
}
static OSStatus loader_dynamic_check(SecCodeRef c, SecCSFlags f, SecRequirementRef r) {
    (void)c; (void)f; (void)r; return errSecParam;
}
static void *loader_open(const char *path, int flags) {
    ++loader_opens;
    if (loader_mutate_environment) { extern char **environ; environ = loader_extra_environment; }
    assert(flags == (RTLD_NOW | RTLD_LOCAL));
    assert(strcmp(path, loader_opens == 1 ?
        "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation" :
        "/System/Library/Frameworks/Security.framework/Security") == 0);
    if (loader_opens == loader_fail_open) return NULL;
    return (void *)(uintptr_t)(loader_alias ? 901 : 900 + loader_opens);
}
static void *loader_symbol(void *handle, const char *name) {
    assert(handle == (void *)(uintptr_t)901 || handle == (void *)(uintptr_t)902);
    ++loader_symbols;
    if (loader_symbols == loader_fail_symbol) return NULL;
#define CUA_SYMBOL(symbol, function) \
    if (!strcmp(name, #symbol)) { __typeof__(&symbol) typed = function; return (void *)typed; }
    CUA_SYMBOL(CFRelease, loader_release_void)
    CUA_SYMBOL(CFURLCreateFromFileSystemRepresentation, fake_url)
    CUA_SYMBOL(CFStringCreateWithCString, fake_string)
    CUA_SYMBOL(CFDictionaryCreate, loader_dictionary)
    CUA_SYMBOL(CFDataCreate, loader_data)
    CUA_SYMBOL(CFDictionaryGetValue, fake_dictionary_value)
    CUA_SYMBOL(CFGetTypeID, fake_type_id)
    CUA_SYMBOL(CFDataGetTypeID, fake_data_type)
    CUA_SYMBOL(CFDataGetLength, fake_data_length)
    CUA_SYMBOL(CFDataGetBytePtr, fake_data_bytes)
    CUA_SYMBOL(SecStaticCodeCreateWithPath, fake_static)
    CUA_SYMBOL(SecCodeCopySigningInformation, fake_signing)
    CUA_SYMBOL(SecRequirementCreateWithString, fake_requirement_error)
    CUA_SYMBOL(SecStaticCodeCheckValidity, loader_static_check)
    CUA_SYMBOL(SecCodeCopySelf, loader_self)
    CUA_SYMBOL(SecCodeCopyGuestWithAttributes, loader_guest)
    CUA_SYMBOL(SecCodeCheckValidity, loader_dynamic_check)
#undef CUA_SYMBOL
    if (!strcmp(name, "kSecCodeInfoUnique")) {
        if (loader_null_value == 1) loader_unique_value = NULL;
        return &loader_unique_value;
    }
    if (!strcmp(name, "kSecGuestAttributeAudit")) {
        if (loader_null_value == 2) loader_audit_value = NULL;
        return &loader_audit_value;
    }
    if (!strcmp(name, "kCFTypeDictionaryKeyCallBacks")) return (void *)&loader_keys;
    if (!strcmp(name, "kCFTypeDictionaryValueCallBacks")) return (void *)&loader_values;
    assert(0); return NULL;
}
static int loader_close(void *handle) {
    assert(loader_closes < 2);
    loader_cf_releases_at_close = fake_cf_releases;
    loader_close_trace[loader_closes++] = (int)(uintptr_t)handle;
    return loader_closes == loader_close_failure ? -1 : 0;
}
static const LoaderOps fake_loader_ops = {loader_open, loader_symbol, loader_close};
static void reset_loader(void) {
    loader_opens = loader_closes = loader_symbols = loader_fail_open = 0;
    loader_fail_symbol = loader_alias = loader_close_failure = loader_null_value = 0;
    loader_cf_releases_at_close = loader_mutate_environment = 0;
    loader_unique_value = (CFStringRef)(uintptr_t)707;
    loader_audit_value = (CFStringRef)(uintptr_t)808;
    memset(loader_close_trace, 0, sizeof loader_close_trace);
}

#endif
