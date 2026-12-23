#define CUA_PROBE_TESTING 1
#include <assert.h>
#include "owned_fixture_probe.c"
#include "owned_fixture_probe_fake.h"

/* Compile-only seam for the exact shim logic; no host signal call is linked
 * into this path. Function-like macros preserve struct sigaction's type name. */
static int shim_mode, shim_calls;
static struct sigaction shim_action;
static int shim_fake_empty(sigset_t *mask) {
    memset(mask, 0, sizeof *mask);
    return shim_mode == 9 ? -1 : 0;
}
static int shim_fake_member(const sigset_t *mask, int sig) {
    (void)mask;
    if (shim_mode == 8) return -1;
    return shim_mode == 4 && sig == SIGUSR1;
}
static int shim_fake_action(int sig, const struct sigaction *action,
                            struct sigaction *observed) {
    assert(sig == SIGCHLD);
    ++shim_calls;
    if (action) {
        assert(!observed && action->sa_handler == SIG_DFL && action->sa_flags == 0);
        shim_action = *action;
        return shim_mode == 1 ? -1 : 0;
    }
    assert(observed);
    if (shim_mode == 2) return -1;
    *observed = shim_action;
    if (shim_mode == 3) observed->sa_handler = SIG_IGN;
    if (shim_mode == 5) observed->sa_flags = SA_NOCLDWAIT;
    if (shim_mode == 6) observed->sa_flags = SA_SIGINFO;
    if (shim_mode == 7) observed->sa_flags = SA_RESTART;
    return 0;
}
#pragma push_macro("sigemptyset")
#pragma push_macro("sigismember")
#undef sigemptyset
#undef sigismember
#define sigaction(...) shim_fake_action(__VA_ARGS__)
#define sigemptyset(...) shim_fake_empty(__VA_ARGS__)
#define sigismember(...) shim_fake_member(__VA_ARGS__)
#include "owned_fixture_sigchld.c"
#undef sigaction
#undef sigemptyset
#undef sigismember
#pragma pop_macro("sigismember")
#pragma pop_macro("sigemptyset")

int main(void) {
    __typeof__(&sigaction) checked_sigaction = shim_fake_action;
    __typeof__(&sigemptyset) checked_empty = shim_fake_empty;
    __typeof__(&sigismember) checked_member = shim_fake_member;
    (void)checked_sigaction; (void)checked_empty; (void)checked_member;
    shim_mode = shim_calls = 0;
    assert(cua_probe_reset_sigchld() == 0 && shim_calls == 2);
    for (shim_mode = 1; shim_mode <= 9; ++shim_mode) {
        shim_calls = 0;
        assert(cua_probe_reset_sigchld() == 1);
    }
    reset_fakes();
    CuaAPI api = fake_api();
    Result r = {.resources_closed = 1};
    char *invalid[] = {"R", "unknown", "/private/test", NULL};
    assert(run_probe(&api, 3, invalid, &r) == 1 && !strcmp(r.reason, "input"));
    /* Allocation failure calls no API/resource release after the failed mint. */
    char *valid[] = {"/private/test/R", "runtime_observations", "/private/test", NULL};
    r = (Result){.resources_closed = 1};
    assert(run_probe(&api, 3, valid, &r) == 1);
    assert(r.reason && !strcmp(r.reason, "api") && r.spawned == 0);

    r = (Result){.resources_closed = 1};
    Context c = {.api = &api, .result = &r, .root = "/private/test", .batch_end = 35};
    strcpy(c.paths[1], "/private/test/A");
    assert(!self_case(&c));
    assert(fake_mach_releases == 1 && r.resources_closed && !r.unknown);

    r = (Result){.resources_closed = 1};
    assert(!requirement(&c, "/private/test/A"));
    assert(fake_cf_releases == 1 && !r.unknown);
    fake_release_failure = 1;
    r = (Result){.resources_closed = 1};
    assert(!requirement(&c, "/private/test/A"));
    assert(fake_cf_releases == 2 && r.unknown && !strcmp(r.reason, "cleanup_unknown"));

    reset_fakes();
    r = (Result){.resources_closed = 1};
    assert(!child_case(&c, 1));
    assert(r.spawned == 1 && r.reaped == 1 && r.active == 0 && r.execs == 0);
    assert(fake_kills == 1 && fake_waits == 1 && fake_actions_destroyed == 1);
    assert(fake_close_count == 10 && !r.unknown && !strcmp(r.reason, "event"));

    reset_fakes(); fake_wait_failure = 1;
    r = (Result){.resources_closed = 1};
    assert(!child_case(&c, 1));
    assert(r.spawned == 1 && r.reaped == 0 && r.active == 1 && r.unknown);
    assert(fake_waits == 1 && fake_kills == 1);
    reset_fakes(); fake_pipe_failure = 2;
    r = (Result){.resources_closed = 1};
    assert(!child_case(&c, 1));
    assert(r.spawned == 0 && fake_close_count == 4 && fake_waits == 0 && !r.unknown);

    reset_fakes(); fake_short_frame = 1;
    r = (Result){.resources_closed = 1};
    assert(!child_case(&c, 1));
    assert(r.spawned == 1 && r.reaped == 1 && r.execs == 0);
    assert(fake_close_count == 9 && fake_waits == 1 && !strcmp(r.reason, "protocol"));

    reset_fakes(); fake_close_failure = 51;
    r = (Result){.resources_closed = 1};
    assert(!child_case(&c, 1));
    assert(r.unknown && !strcmp(r.reason, "cleanup_unknown") && fake_closed[51] == 1);
    assert(fake_waits == 1 && fake_kills == 1);
    reset_fakes(); fake_partial_static = 1;
    r = (Result){.resources_closed = 1};
    assert(!requirement(&c, "/private/test/A"));
    assert(fake_ref_counts[1] == 1 && fake_ref_counts[2] == 1);

    reset_fakes(); fake_full_requirement = 1;
    r = (Result){.resources_closed = 1};
    assert(!requirement(&c, "/private/test/A"));
    assert(fake_cf_releases == 5 && !strcmp(r.reason, "api"));
    for (int i = 1; i <= 5; ++i) assert(fake_ref_counts[i] == 1);

    reset_fakes(); fake_action_failure = 1;
    r = (Result){.resources_closed = 1};
    assert(!child_case(&c, 1));
    assert(r.spawned == 0 && fake_close_count == 9 && fake_actions_destroyed == 0);

    union { max_align_t alignment; unsigned char bytes[512]; } message;
    memset(&message, 0, sizeof message);
    mach_msg_header_t *header = (void *)message.bytes;
    header->msgh_size = sizeof *header; header->msgh_id = 57;
    header->msgh_bits = MACH_MSGH_BITS(0, MACH_MSG_TYPE_PORT_SEND);
    header->msgh_local_port = 71;
    size_t offset = (sizeof *header + 3u) & ~3u;
    mach_msg_audit_trailer_t *trailer = (void *)(message.bytes + offset);
    trailer->msgh_trailer_type = MACH_MSG_TRAILER_FORMAT_0;
    trailer->msgh_trailer_size = sizeof *trailer;
    audit_token_t token;
    assert(received_token(message.bytes, sizeof message, 71, &token));
    header->msgh_bits |= MACH_MSGH_BITS_COMPLEX;
    assert(!received_token(message.bytes, sizeof message, 71, &token));
    header->msgh_bits = MACH_MSGH_BITS(0, MACH_MSG_TYPE_PORT_SEND);
    header->msgh_voucher_port = 72;
    assert(!received_token(message.bytes, sizeof message, 71, &token));
    header->msgh_voucher_port = MACH_PORT_NULL;
    header->msgh_size = UINT32_MAX;
    assert(!received_token(message.bytes, sizeof message, 71, &token));
    header->msgh_size = sizeof *header;
    trailer->msgh_trailer_size--;
    assert(!received_token(message.bytes, sizeof message, 71, &token));
    trailer->msgh_trailer_size++;
    assert(!received_token(message.bytes, offset + sizeof *trailer - 1, 71, &token));
    reset_fakes(); fake_missing_event = 1;
    r = (Result){.resources_closed = 1, .spawned = 1, .active = 1};
    assert(!await_exec(&c, 82, 99, 18));
    cleanup_child(&c, 99, 0, 0);
    assert(!strcmp(r.reason, "event") && fake_waits == 1 && fake_kills == 1);

    reset_fakes();
    r = (Result){.resources_closed = 1, .spawned = 1, .active = 1};
    int lost = 0;
    assert(!observe_exit(&c, 82, 99, 18, &lost));
    assert(lost && r.unknown && !strcmp(r.reason, "cleanup_unknown"));
    cleanup_child(&c, 99, 0, lost);
    assert(fake_kills == 0 && fake_waits == 0 && r.active == 1 && r.reaped == 0);
    return 0;
}
