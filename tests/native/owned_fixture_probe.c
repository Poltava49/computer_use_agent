/* Development-only console observations. This is not a native product bridge. */
#include "owned_fixture_wire.h"
#include <CoreFoundation/CoreFoundation.h>
#include <Security/Security.h>
#include <bsm/libbsm.h>
#include <fcntl.h>
#include <dlfcn.h>
#include <mach/mach.h>
#include <mach/task_info.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/event.h>
#include <sys/stat.h>
#include <sys/wait.h>

#define CUA_SYSTEM_APIS(X) \
    X(calloc) X(free) X(close) X(pipe) X(fcntl) X(open) X(read) X(write) \
    X(poll) X(kill) X(waitpid) X(waitid) X(kqueue) X(kevent) X(lstat) \
    X(clock_gettime) X(sigaction) X(posix_spawn) \
    X(posix_spawn_file_actions_init) X(posix_spawn_file_actions_destroy) \
    X(posix_spawn_file_actions_adddup2) X(posix_spawn_file_actions_addclose) \
    X(posix_spawnattr_init) X(posix_spawnattr_destroy) X(posix_spawnattr_setflags) \
    X(mach_port_allocate) X(mach_port_insert_right) X(mach_port_mod_refs) \
    X(mach_port_deallocate) X(mach_msg) X(task_name_for_pid) X(task_info)

#define CUA_CF_APIS(X) \
    X(CFRelease) X(CFURLCreateFromFileSystemRepresentation) X(CFStringCreateWithCString) \
    X(CFDictionaryCreate) X(CFDataCreate) X(CFDictionaryGetValue) \
    X(CFGetTypeID) X(CFDataGetTypeID) X(CFDataGetLength) X(CFDataGetBytePtr)

#define CUA_SEC_APIS(X) \
    X(SecStaticCodeCreateWithPath) X(SecCodeCopySigningInformation) \
    X(SecRequirementCreateWithString) X(SecStaticCodeCheckValidity) \
    X(SecCodeCopySelf) X(SecCodeCopyGuestWithAttributes) X(SecCodeCheckValidity)

typedef struct CuaAPI CuaAPI;
struct CuaAPI {
#define CUA_FIELD(name) __typeof__(&name) name;
    CUA_SYSTEM_APIS(CUA_FIELD)
    CUA_CF_APIS(CUA_FIELD)
    CUA_SEC_APIS(CUA_FIELD)
#undef CUA_FIELD
    int (*release_cf)(const CuaAPI *, CFTypeRef);
    CFStringRef code_unique_key, guest_audit_key;
    const CFDictionaryKeyCallBacks *dictionary_keys;
    const CFDictionaryValueCallBacks *dictionary_values;
};

#ifndef CUA_PROBE_TESTING
static int native_release_cf(const CuaAPI *api, CFTypeRef ref) { api->CFRelease(ref); return 1; }
static const CuaAPI native_api = {
#define CUA_NATIVE(name) .name = name,
    CUA_SYSTEM_APIS(CUA_NATIVE)
#undef CUA_NATIVE
    .release_cf = native_release_cf
};
#endif

typedef struct {
    int self_ok, other_ok, same_ok, spawned, reaped, active, execs;
    int resources_closed, unknown, cf_uncertain;
    const char *reason;
} Result;

typedef struct {
    const CuaAPI *api;
    Result *result;
    char paths[4][CUA_ROOT_MAX + 16];
    const char *root;
    double batch_end;
} Context;

static double now_time(Context *c) {
    struct timespec value;
    if (c->api->clock_gettime(CLOCK_MONOTONIC, &value) != 0) return -1;
    return (double)value.tv_sec + (double)value.tv_nsec / 1e9;
}
static void fail(Context *c, const char *reason) {
    if (!c->result->reason) c->result->reason = reason;
}
static void uncertain(Context *c) {
    c->result->unknown = 1;
    c->result->resources_closed = 0;
    c->result->reason = "cleanup_unknown";
}
static void release_ref(Context *c, CFTypeRef ref) {
    if (ref && !c->api->release_cf(c->api, ref)) {
        c->result->cf_uncertain = 1; uncertain(c);
    }
}
static void close_fd(Context *c, int *fd) {
    if (*fd < 0) return;
    int owned = *fd;
    *fd = -1; /* A close error must never cause a retry on a reused descriptor. */
    if (c->api->close(owned) != 0) uncertain(c);
}
static int remaining(Context *c, double end, struct timespec *out) {
    double now = now_time(c);
    if (now < 0) { fail(c, "api"); return 0; }
    double amount = (end < c->batch_end ? end : c->batch_end) - now;
    if (amount <= 0) { fail(c, "deadline"); return 0; }
    out->tv_sec = (time_t)amount;
    out->tv_nsec = (long)((amount - (double)out->tv_sec) * 1e9);
    return 1;
}
static int frame(Context *c, int fd, unsigned char opcode, int sending, double end) {
    unsigned char bytes[8] = {opcode, 0, 0, 0, 0, 0, 0, 1};
    size_t offset = 0;
    while (offset != sizeof bytes) {
        struct timespec rem;
        if (!remaining(c, end, &rem)) return 0;
        long ms = rem.tv_sec * 1000 + rem.tv_nsec / 1000000;
        struct pollfd p = {fd, sending ? POLLOUT : POLLIN, 0};
        int ready = c->api->poll(&p, 1, (int)ms + 1);
        if (ready < 0 && errno == EINTR) continue;
        if (ready <= 0) { fail(c, ready == 0 ? "deadline" : "api"); return 0; }
        if (p.revents & (POLLERR | POLLNVAL)) { fail(c, "protocol"); return 0; }
        ssize_t count = sending ? c->api->write(fd, bytes + offset, 8 - offset)
                               : c->api->read(fd, bytes + offset, 8 - offset);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0 || count > (ssize_t)(8 - offset)) {
            fail(c, "protocol"); return 0;
        }
        offset += (size_t)count;
    }
    unsigned char expected[8] = {opcode, 0, 0, 0, 0, 0, 0, 1};
    if (memcmp(bytes, expected, 8) != 0) { fail(c, "protocol"); return 0; }
    return 1;
}

static int no_extra_frame(Context *c, int fd) {
    struct pollfd p = {fd, POLLIN, 0};
    int ready = c->api->poll(&p, 1, 0);
    if (ready != 0) { fail(c, "protocol"); return 0; }
    return 1;
}

/* The OS supplies identity bytes. Formatting a standard requirement is not hashing. */
static SecRequirementRef requirement(Context *c, const char *path) {
    CFURLRef url = NULL;
    SecStaticCodeRef code = NULL;
    CFDictionaryRef info = NULL;
    CFStringRef text = NULL;
    SecRequirementRef req = NULL;
    int created = 0;
    url = c->api->CFURLCreateFromFileSystemRepresentation(NULL,
        (const UInt8 *)path, (CFIndex)strlen(path), false);
    if (!url || c->api->SecStaticCodeCreateWithPath(url, 0, &code) != errSecSuccess ||
        !code || c->api->SecCodeCopySigningInformation(code, 0, &info) != errSecSuccess ||
        !info) goto done;
    CFDataRef identity = c->api->CFDictionaryGetValue(info, c->api->code_unique_key);
    if (!identity || c->api->CFGetTypeID(identity) != c->api->CFDataGetTypeID()) goto done;
    CFIndex length = c->api->CFDataGetLength(identity);
    if (length <= 0 || length > 64) goto done;
    const UInt8 *bytes = c->api->CFDataGetBytePtr(identity);
    if (!bytes) goto done;
    char expression[144] = "cdhash H\"";
    static const char digits[] = "0123456789abcdef";
    for (CFIndex i = 0; i < length; ++i) {
        expression[9 + 2 * i] = digits[bytes[i] >> 4];
        expression[10 + 2 * i] = digits[bytes[i] & 15];
    }
    expression[9 + 2 * length] = '"';
    expression[10 + 2 * length] = 0;
    text = c->api->CFStringCreateWithCString(NULL, expression, kCFStringEncodingUTF8);
    if (!text || c->api->SecRequirementCreateWithString(text, 0, &req) != errSecSuccess)
        goto done;
    created = req != NULL;
done:
    release_ref(c, text); release_ref(c, info); release_ref(c, code); release_ref(c, url);
    if (!created || c->result->unknown) { release_ref(c, req); req = NULL; }
    if (!req) fail(c, "api");
    return req;
}
static int static_check(Context *c, const char *path, SecRequirementRef req, int expected) {
    CFURLRef url = c->api->CFURLCreateFromFileSystemRepresentation(NULL,
        (const UInt8 *)path, (CFIndex)strlen(path), false);
    SecStaticCodeRef code = NULL;
    int ok = 0;
    if (url && c->api->SecStaticCodeCreateWithPath(url, 0, &code) == errSecSuccess && code) {
        OSStatus status = c->api->SecStaticCodeCheckValidity(code,
            kSecCSNoNetworkAccess, req);
        ok = expected ? status == errSecSuccess : status == errSecCSReqFailed;
    }
    release_ref(c, code); release_ref(c, url);
    if (!ok) fail(c, "identity");
    return ok && !c->result->unknown;
}
static int dynamic_check(Context *c, audit_token_t token, SecRequirementRef req,
                         int expected) {
    CFDataRef data = c->api->CFDataCreate(NULL, (const UInt8 *)&token, sizeof token);
    CFDictionaryRef attrs = NULL;
    SecCodeRef code = NULL;
    int ok = 0;
    if (data) {
        const void *keys[] = {c->api->guest_audit_key};
        const void *values[] = {data};
        attrs = c->api->CFDictionaryCreate(NULL, keys, values, 1,
            c->api->dictionary_keys, c->api->dictionary_values);
    }
    if (attrs && c->api->SecCodeCopyGuestWithAttributes(NULL, attrs, 0, &code) ==
        errSecSuccess && code) {
        OSStatus status = c->api->SecCodeCheckValidity(code, kSecCSNoNetworkAccess, req);
        ok = expected ? status == errSecSuccess : status == errSecCSReqFailed;
    }
    release_ref(c, code); release_ref(c, attrs); release_ref(c, data);
    if (!ok) fail(c, "identity");
    return ok && !c->result->unknown;
}
static int task_token(Context *c, pid_t pid, audit_token_t *token) {
    mach_port_t task = MACH_PORT_NULL;
    if (c->api->task_name_for_pid(mach_task_self(), pid, &task) != KERN_SUCCESS ||
        task == MACH_PORT_NULL) { fail(c, "api"); return 0; }
    mach_msg_type_number_t count = TASK_AUDIT_TOKEN_COUNT;
    kern_return_t got = c->api->task_info(task, TASK_AUDIT_TOKEN,
        (task_info_t)token, &count);
    if (c->api->mach_port_deallocate(mach_task_self(), task) != KERN_SUCCESS)
        uncertain(c);
    if (got != KERN_SUCCESS || count != TASK_AUDIT_TOKEN_COUNT ||
        audit_token_to_pid(*token) != pid) { fail(c, "api"); return 0; }
    return !c->result->unknown;
}

static int mach_remaining(Context *c, double end, mach_msg_timeout_t *timeout) {
    struct timespec value;
    if (!remaining(c, end, &value)) return 0;
    long millis = value.tv_sec * 1000 + value.tv_nsec / 1000000;
    if (millis <= 0) { fail(c, "deadline"); return 0; }
    *timeout = (mach_msg_timeout_t)(millis < 1000 ? millis : 1000);
    return 1;
}
static int received_token(const unsigned char *bytes, size_t capacity,
                          mach_port_t port, audit_token_t *token) {
    if (capacity < sizeof(mach_msg_header_t)) return 0;
    const mach_msg_header_t *header = (const void *)bytes;
    if (header->msgh_size != sizeof *header || header->msgh_id != 57 ||
        header->msgh_bits != MACH_MSGH_BITS(0, MACH_MSG_TYPE_PORT_SEND) ||
        header->msgh_remote_port != MACH_PORT_NULL || header->msgh_local_port != port ||
        header->msgh_voucher_port != MACH_PORT_NULL) return 0;
    size_t offset = (sizeof *header + 3u) & ~3u;
    if (capacity - offset < sizeof(mach_msg_audit_trailer_t)) return 0;
    const mach_msg_audit_trailer_t *trailer = (const void *)(bytes + offset);
    if (trailer->msgh_trailer_type != MACH_MSG_TRAILER_FORMAT_0 ||
        trailer->msgh_trailer_size != sizeof *trailer) return 0;
    *token = trailer->msgh_audit;
    return 1;
}

static int self_case(Context *c) {
    mach_port_t port = MACH_PORT_NULL;
    SecRequirementRef req = NULL, a = NULL;
    SecCodeRef self = NULL;
    int ok = 0, send_owned = 0;
    double end = now_time(c) + 5;
    if (c->api->mach_port_allocate(mach_task_self(), MACH_PORT_RIGHT_RECEIVE,
                                  &port) != KERN_SUCCESS) goto done;
    if (c->api->mach_port_insert_right(mach_task_self(), port, port,
                                      MACH_MSG_TYPE_MAKE_SEND) != KERN_SUCCESS) goto done;
    send_owned = 1;
    mach_msg_header_t message = {0};
    message.msgh_bits = MACH_MSGH_BITS(MACH_MSG_TYPE_COPY_SEND, 0);
    message.msgh_size = sizeof message;
    message.msgh_remote_port = port;
    message.msgh_id = 57;
    mach_msg_timeout_t timeout;
    if (!mach_remaining(c, end, &timeout)) goto done;
    if (c->api->mach_msg(&message, MACH_SEND_MSG | MACH_SEND_TIMEOUT,
        sizeof message, 0, MACH_PORT_NULL, timeout, MACH_PORT_NULL) != MACH_MSG_SUCCESS)
        goto done;
    union { max_align_t alignment; unsigned char bytes[512]; } buffer;
    memset(&buffer, 0, sizeof buffer);
    mach_msg_header_t *received = (mach_msg_header_t *)buffer.bytes;
    if (!mach_remaining(c, end, &timeout)) goto done;
    if (c->api->mach_msg(received, MACH_RCV_MSG | MACH_RCV_TIMEOUT |
        MACH_RCV_TRAILER_TYPE(MACH_MSG_TRAILER_FORMAT_0) |
        MACH_RCV_TRAILER_ELEMENTS(MACH_RCV_TRAILER_AUDIT), 0,
        sizeof buffer, port, timeout, MACH_PORT_NULL) != MACH_MSG_SUCCESS) goto done;
    audit_token_t sender;
    if (!received_token(buffer.bytes, sizeof buffer, port, &sender) ||
        audit_token_to_pid(sender) != getpid()) { fail(c, "protocol"); goto done; }
    audit_token_t current;
    mach_msg_type_number_t count = TASK_AUDIT_TOKEN_COUNT;
    if (c->api->task_info(mach_task_self(), TASK_AUDIT_TOKEN, (task_info_t)&current,
                         &count) != KERN_SUCCESS || count != TASK_AUDIT_TOKEN_COUNT ||
        memcmp(&current, &sender, sizeof current)) goto done;
    req = requirement(c, c->paths[0]);
    if (!req || c->api->SecCodeCopySelf(0, &self) != errSecSuccess || !self ||
        c->api->SecCodeCheckValidity(self, kSecCSNoNetworkAccess, req) != errSecSuccess ||
        !dynamic_check(c, sender, req, 1)) goto done;
    a = requirement(c, c->paths[1]);
    if (!a || !static_check(c, c->paths[1], a, 1) ||
        !static_check(c, c->paths[3], a, 1) || !static_check(c, c->paths[2], a, 0))
        goto done;
    ok = 1;
done:
    release_ref(c, a); release_ref(c, self); release_ref(c, req);
    if (send_owned && c->api->mach_port_deallocate(mach_task_self(), port) != KERN_SUCCESS)
        uncertain(c);
    if (port != MACH_PORT_NULL && c->api->mach_port_mod_refs(mach_task_self(), port,
        MACH_PORT_RIGHT_RECEIVE, -1) != KERN_SUCCESS) uncertain(c);
    struct timespec rem;
    if (!remaining(c, end, &rem)) ok = 0;
    if (!ok) fail(c, "api");
    return ok && !c->result->unknown;
}

static int safe_pipe(Context *c, int out[2]) {
    int raw[2] = {-1, -1};
    if (c->api->pipe(raw) != 0) { fail(c, "api"); return 0; }
    int ok = 1;
    for (int i = 0; i < 2; ++i) {
        out[i] = c->api->fcntl(raw[i], F_DUPFD_CLOEXEC, 5);
        if (out[i] < 0) ok = 0;
        close_fd(c, &raw[i]);
    }
    ok = ok && !c->result->unknown;
    if (!ok) { close_fd(c, &out[0]); close_fd(c, &out[1]); fail(c, "api"); }
    return ok;
}
static int await_exec(Context *c, int queue, pid_t pid, double end) {
    for (;;) {
        struct timespec rem;
        struct kevent event;
        if (!remaining(c, end, &rem)) return 0;
        int count = c->api->kevent(queue, NULL, 0, &event, 1, &rem);
        if (count < 0 && errno == EINTR) continue;
        if (count != 1 || event.ident != (uintptr_t)pid || event.filter != EVFILT_PROC ||
            (event.flags & EV_ERROR) || (event.fflags & NOTE_EXIT)) {
            fail(c, "event"); return 0;
        }
        if (event.fflags & NOTE_EXEC) return 1;
    }
}
static int observe_exit(Context *c, int queue, pid_t pid, double end, int *lost) {
    for (int pass = 0; pass < 2; ++pass) {
        siginfo_t info;
        for (;;) {
            memset(&info, 0, sizeof info);
            if (c->api->waitid(P_PID, (id_t)pid, &info, WEXITED | WNOHANG | WNOWAIT)) {
                if (errno == EINTR) continue;
                *lost = 1; uncertain(c); return 0;
            }
            if (info.si_pid == pid) break;
            if (info.si_pid != 0) { *lost = 1; uncertain(c); return 0; }
            struct timespec rem;
            struct kevent event;
            if (!remaining(c, end, &rem)) return 0;
            if (c->api->kevent(queue, NULL, 0, &event, 1, &rem) < 0 && errno != EINTR) {
                fail(c, "event"); return 0;
            }
        }
        if (info.si_code != CLD_EXITED || info.si_status != 0) {
            fail(c, "protocol"); return 0;
        }
    }
    return 1;
}
static void cleanup_child(Context *c, pid_t pid, int reaped, int lost) {
    if (pid <= 0 || reaped || lost) return;
    if (c->api->kill(pid, SIGKILL) != 0 && errno != ESRCH) uncertain(c);
    int value;
    pid_t got;
    do { got = c->api->waitpid(pid, &value, 0); } while (got < 0 && errno == EINTR);
    if (got == pid) { c->result->reaped++; c->result->active--; }
    else uncertain(c);
}
static int child_case(Context *c, int other) {
    int control[2] = {-1,-1}, status[2] = {-1,-1};
    int null_fd = -1, queue = -1, actions_owned = 0, attributes_owned = 0;
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attributes;
    pid_t pid = -1;
    int ok = 0, reaped = 0, reap_attempted = 0;
    audit_token_t before, after;
    SecRequirementRef a = NULL, b = NULL;
    double end = now_time(c) + 8;
    if (!safe_pipe(c, control) || !safe_pipe(c, status)) goto done;
    null_fd = c->api->open("/dev/null", O_RDWR | O_CLOEXEC);
    if (null_fd < 0 || c->api->posix_spawn_file_actions_init(&actions)) goto done;
    actions_owned = 1;
    if (c->api->posix_spawnattr_init(&attributes)) goto done;
    attributes_owned = 1;
    if (c->api->posix_spawnattr_setflags(&attributes, POSIX_SPAWN_CLOEXEC_DEFAULT)) goto done;
    for (int i = 0; i <= 2; ++i)
        if (c->api->posix_spawn_file_actions_adddup2(&actions, null_fd, i)) goto done;
    if (c->api->posix_spawn_file_actions_adddup2(&actions, control[0], 3) ||
        c->api->posix_spawn_file_actions_adddup2(&actions, status[1], 4)) goto done;
    char *args[] = {c->paths[1], "stage0", other ? "other" : "same", (char *)c->root, NULL};
    char *env[] = {"PATH=/usr/bin:/bin", "LANG=C", "LC_ALL=C", "TZ=UTC", NULL};
    if (c->api->posix_spawn(&pid, c->paths[1], &actions, &attributes, args, env)) {
        pid = -1; goto done;
    }
    c->result->spawned++; c->result->active++;
    close_fd(c, &control[0]); close_fd(c, &status[1]); close_fd(c, &null_fd);
    if (c->result->unknown) goto done;
    if (!frame(c, status[0], CUA_READY0, 0, end)) goto done;
    queue = c->api->kqueue();
    if (queue < 0) goto done;
    struct kevent registration, receipt;
    EV_SET(&registration, (uintptr_t)pid, EVFILT_PROC, EV_ADD | EV_ENABLE | EV_RECEIPT,
           NOTE_EXEC | NOTE_EXIT, 0, NULL);
    struct timespec zero = {0,0};
    if (c->api->kevent(queue, &registration, 1, &receipt, 1, &zero) != 1 ||
        !(receipt.flags & EV_ERROR) || receipt.data != 0) { fail(c, "event"); goto done; }
    if (!task_token(c, pid, &before)) goto done;
    a = requirement(c, c->paths[1]);
    if (!a || !dynamic_check(c, before, a, 1)) goto done;
    struct kevent event;
    int events = c->api->kevent(queue, NULL, 0, &event, 1, &zero);
    if (events != 0) { fail(c, "event"); goto done; }
    if (!no_extra_frame(c, status[0])) goto done;
    if (!frame(c, control[1], CUA_GO, 1, end) ||
        !frame(c, status[0], CUA_READY1, 0, end)) goto done;
    c->result->execs++;
    if (!await_exec(c, queue, pid, end)) goto done;
    if (!task_token(c, pid, &after) ||
        audit_token_to_pidversion(before) == audit_token_to_pidversion(after)) {
        fail(c, "identity"); goto done;
    }
    if (other) {
        b = requirement(c, c->paths[2]);
        if (!b || !dynamic_check(c, after, b, 1) || !dynamic_check(c, after, a, 0))
            goto done;
    } else if (!dynamic_check(c, after, a, 1)) goto done;
    if (!no_extra_frame(c, status[0]) || !frame(c, control[1], CUA_EXIT, 1, end)) goto done;
    if (!observe_exit(c, queue, pid, end, &reap_attempted)) goto done;
    struct timespec final_remaining;
    if (!remaining(c, end, &final_remaining)) goto done;
    int status_value;
    pid_t got;
    reap_attempted = 1;
    do { got = c->api->waitpid(pid, &status_value, 0); } while (got < 0 && errno == EINTR);
    if (got != pid) { uncertain(c); goto done; }
    reaped = 1; c->result->reaped++; c->result->active--;
    ok = WIFEXITED(status_value) && WEXITSTATUS(status_value) == 0;
    if (!remaining(c, end, &final_remaining)) ok = 0;
done:
    close_fd(c, &control[0]); close_fd(c, &control[1]);
    close_fd(c, &status[0]); close_fd(c, &status[1]); close_fd(c, &null_fd);
    close_fd(c, &queue);
    release_ref(c, a); release_ref(c, b);
    if (actions_owned && c->api->posix_spawn_file_actions_destroy(&actions)) uncertain(c);
    if (attributes_owned && c->api->posix_spawnattr_destroy(&attributes)) uncertain(c);
    cleanup_child(c, pid, reaped, reap_attempted);
    struct timespec final_remaining_cleanup;
    if (!remaining(c, end, &final_remaining_cleanup)) ok = 0;
    if (!ok) fail(c, "api");
    return ok && !c->result->unknown;
}

static int admit_probe(int argc, char **argv, Result *r) {
    if (argc != 3 || strcmp(argv[1], "runtime_observations") || !cua_valid_root(argv[2])) {
        r->reason = "input"; return 0;
    }
    char expected[CUA_ROOT_MAX + 16];
    int name_length = snprintf(expected, sizeof expected, "%s/R", argv[2]);
    if (name_length < 0 || (size_t)name_length >= sizeof expected ||
        strcmp(argv[0], expected) || !cua_valid_environment()) {
        r->reason = "input"; return 0;
    }
    return 1;
}
static int run_admitted(const CuaAPI *api, const char *root, double batch_end, Result *r) {
    Context *c = NULL;
    c = api->calloc(1, sizeof *c);
    if (!c) { r->reason = "api"; return 1; }
    c->api = api; c->result = r; c->root = root;
    double start = now_time(c);
    c->batch_end = batch_end;
    if (start >= batch_end) { fail(c, "deadline"); goto done; }
    struct stat value;
    if (start < 0 || api->lstat(c->root, &value) || !S_ISDIR(value.st_mode)) {
        fail(c, "input"); goto done;
    }
    static const char *names[] = {"R", "A", "B", "A-copy"};
    for (int i = 0; i < 4; ++i) {
        int count = snprintf(c->paths[i], sizeof c->paths[i], "%s/%s", c->root, names[i]);
        if (count < 0 || (size_t)count >= sizeof c->paths[i] ||
            api->lstat(c->paths[i], &value) || !S_ISREG(value.st_mode)) {
            fail(c, "input"); goto done;
        }
    }
    struct sigaction action;
    memset(&action, 0, sizeof action);
    action.sa_handler = SIG_DFL;
    if (sigemptyset(&action.sa_mask) || api->sigaction(SIGCHLD, &action, NULL)) {
        fail(c, "api"); goto done;
    }
    action.sa_handler = SIG_IGN;
    if (api->sigaction(SIGPIPE, &action, NULL)) { fail(c, "api"); goto done; }
    r->self_ok = self_case(c);
    if (!r->self_ok) goto done;
    r->other_ok = child_case(c, 1);
    if (!r->other_ok) goto done;
    r->same_ok = child_case(c, 0);
done:
    api->free(c);
    if (!r->reason && r->self_ok && r->other_ok && r->same_ok) return 0;
    /* A generic native failure is not evidence that an API is unavailable.
       This runner conservatively reports failed; exit2 is reserved for an
       explicitly established unsupported profile, never inferred from api. */
    return 1;
}
typedef struct {
    __typeof__(&dlopen) open;
    __typeof__(&dlsym) symbol;
    __typeof__(&dlclose) close;
} LoaderOps;

typedef struct {
    CuaAPI api;
    void *handles[2];
    unsigned char close_attempted[2];
    int ready, retired;
} LoadedAPI;

#ifndef CUA_PROBE_TESTING
static const LoaderOps native_loader_ops = {dlopen, dlsym, dlclose};
#endif

static int load_frameworks(LoadedAPI *owned, const LoaderOps *loader,
                           const CuaAPI *base) {
    if (owned->handles[0] || owned->handles[1] || owned->ready || owned->retired) return 0;
    owned->api = *base;
    const char *paths[2] = {
        "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation",
        "/System/Library/Frameworks/Security.framework/Security"
    };
    for (int i = 0; i < 2; ++i) {
        owned->handles[i] = loader->open(paths[i], RTLD_NOW | RTLD_LOCAL);
        if (!owned->handles[i]) return 0;
    }
#define CUA_RESOLVE_CF(name) \
    owned->api.name = (__typeof__(owned->api.name))loader->symbol(owned->handles[0], #name); \
    if (!owned->api.name) return 0;
    CUA_CF_APIS(CUA_RESOLVE_CF)
#undef CUA_RESOLVE_CF
#define CUA_RESOLVE_SEC(name) \
    owned->api.name = (__typeof__(owned->api.name))loader->symbol(owned->handles[1], #name); \
    if (!owned->api.name) return 0;
    CUA_SEC_APIS(CUA_RESOLVE_SEC)
#undef CUA_RESOLVE_SEC
    const CFStringRef *unique = loader->symbol(owned->handles[1], "kSecCodeInfoUnique");
    if (!unique || !*unique) return 0;
    owned->api.code_unique_key = *unique;
    const CFStringRef *audit = loader->symbol(owned->handles[1], "kSecGuestAttributeAudit");
    if (!audit || !*audit) return 0;
    owned->api.guest_audit_key = *audit;
    owned->api.dictionary_keys = loader->symbol(owned->handles[0],
                                               "kCFTypeDictionaryKeyCallBacks");
    if (!owned->api.dictionary_keys) return 0;
    owned->api.dictionary_values = loader->symbol(owned->handles[0],
                                                 "kCFTypeDictionaryValueCallBacks");
    if (!owned->api.dictionary_values) return 0;
    owned->ready = 1;
    return 1;
}
static void retire_frameworks(LoadedAPI *owned, const LoaderOps *loader, Result *r) {
    if (owned->retired) return;
    owned->retired = 1;
    owned->ready = 0;
    memset(&owned->api, 0, sizeof owned->api);
    if (r->cf_uncertain) {
        r->unknown = 1; r->resources_closed = 0; r->reason = "cleanup_unknown";
        return; /* Keep possibly live CF objects' code/data mapped. */
    }
    for (int i = 1; i >= 0; --i) {
        if (!owned->handles[i] || owned->close_attempted[i]) continue;
        owned->close_attempted[i] = 1;
        if (loader->close(owned->handles[i]) != 0) {
            r->unknown = 1; r->resources_closed = 0; r->reason = "cleanup_unknown";
        }
    }
}
static int execute_probe(LoadedAPI *owned, const LoaderOps *loader, const CuaAPI *base,
                          int argc, char **argv, Result *r) {
    if (owned->handles[0] || owned->handles[1] || owned->ready || owned->retired) {
        r->reason = "ownership"; return 1;
    }
    if (!admit_probe(argc, argv, r)) return 1;
    char root[CUA_ROOT_MAX + 1];
    memcpy(root, argv[2], strlen(argv[2]) + 1);
    struct timespec started;
    if (base->clock_gettime(CLOCK_MONOTONIC, &started)) { r->reason = "api"; return 1; }
    double batch_end = (double)started.tv_sec + (double)started.tv_nsec / 1e9 + 25;
    int code = 1;
    if (!load_frameworks(owned, loader, base)) r->reason = "api";
    else code = run_admitted(&owned->api, root, batch_end, r);
    retire_frameworks(owned, loader, r);
    if (code == 0 && !r->unknown) {
        struct timespec finished;
        if (base->clock_gettime(CLOCK_MONOTONIC, &finished)) { r->reason = "api"; code = 1; }
        else if ((double)finished.tv_sec + (double)finished.tv_nsec / 1e9 >= batch_end) {
            r->reason = "deadline"; code = 1;
        }
    }
    return r->unknown ? 1 : code;
}

#ifdef CUA_PROBE_TESTING
static int run_probe(const CuaAPI *api, int argc, char **argv, Result *r) {
    if (!admit_probe(argc, argv, r)) return 1;
    struct timespec start;
    if (api->clock_gettime(CLOCK_MONOTONIC, &start)) { r->reason = "api"; return 1; }
    double end = (double)start.tv_sec + (double)start.tv_nsec / 1e9 + 25;
    return run_admitted(api, argv[2], end, r);
}
#endif

#ifndef CUA_PROBE_TESTING
int main(int argc, char **argv) {
    Result r = {.resources_closed = 1};
    LoadedAPI owned = {0}; /* Includes retained uncertain leases until process exit. */
    int code = execute_probe(&owned, &native_loader_ops, &native_api, argc, argv, &r);
    const char *status = code == 0 ? "passed" : code == 2 ? "unavailable" : "failed";
    printf("{\"schema_version\":1,\"stage\":\"runtime_observations\","
        "\"status\":\"%s\",\"reason\":\"%s\",\"self_case_passed\":%s,"
        "\"other_build_case_passed\":%s,\"same_build_case_passed\":%s,"
        "\"children_spawned\":%d,\"children_reaped\":%d,\"active_children\":%d,"
        "\"intentional_execs\":%d,\"all_owned_rights_closed\":%s,"
        "\"cleanup_unknown\":%s,\"native_bridge_proof\":false}\n",
        status, r.reason ? r.reason : "none", r.self_ok ? "true" : "false",
        r.other_ok ? "true" : "false", r.same_ok ? "true" : "false", r.spawned,
        r.reaped, r.active, r.execs, r.resources_closed ? "true" : "false",
        r.unknown ? "true" : "false");
    return code;
}
#endif
