#ifndef CUA_OWNED_FIXTURE_WIRE_H
#define CUA_OWNED_FIXTURE_WIRE_H

#include <errno.h>
#include <poll.h>
#include <stdint.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define CUA_FRAME_SIZE 8
#define CUA_ROOT_MAX 1024
#define CUA_CONTROL_FD 3
#define CUA_STATUS_FD 4
#define CUA_READY0 1
#define CUA_GO 2
#define CUA_READY1 3
#define CUA_EXIT 4

static inline double cua_now(void) {
    struct timespec value;
    if (clock_gettime(CLOCK_MONOTONIC, &value) != 0) return -1;
    return (double)value.tv_sec + (double)value.tv_nsec / 1000000000.0;
}

static inline int cua_frame(int fd, uint8_t opcode, int sending, double deadline) {
    uint8_t bytes[CUA_FRAME_SIZE] = {opcode, 0, 0, 0, 0, 0, 0, 1};
    size_t offset = 0;
    while (offset != sizeof bytes) {
        double now = cua_now();
        if (now < 0 || now >= deadline) return 0;
        struct pollfd p = {fd, sending ? POLLOUT : POLLIN, 0};
        double remaining = (deadline - now) * 1000;
        int timeout = remaining > 10000 ? 10000 : (int)remaining + 1;
        int ready = poll(&p, 1, timeout);
        if (ready < 0 && errno == EINTR) continue;
        if (ready <= 0 || (p.revents & (POLLERR | POLLNVAL))) return 0;
        ssize_t count = sending ? write(fd, bytes + offset, sizeof bytes - offset)
                               : read(fd, bytes + offset, sizeof bytes - offset);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0) return 0;
        offset += (size_t)count;
    }
    const uint8_t expected[CUA_FRAME_SIZE] = {opcode, 0, 0, 0, 0, 0, 0, 1};
    return memcmp(bytes, expected, sizeof bytes) == 0;
}
static inline int cua_valid_root(const char *root) {
    if (!root || root[0] != '/' || strlen(root) > CUA_ROOT_MAX) return 0;
    /* Reject malformed UTF8, surrogates and noncanonical overlong sequences. */
    const unsigned char *p = (const unsigned char *)root;
    while (*p) {
        uint32_t scalar; unsigned int count;
        if (*p < 128) { ++p; continue; }
        if (*p >= 0xc2 && *p <= 0xdf) { scalar = *p & 31; count = 1; }
        else if (*p >= 0xe0 && *p <= 0xef) { scalar = *p & 15; count = 2; }
        else if (*p >= 0xf0 && *p <= 0xf4) { scalar = *p & 7; count = 3; }
        else return 0;
        ++p;
        for (unsigned int i = 0; i < count; ++i) {
            if ((*p & 0xc0) != 0x80) return 0;
            scalar = (scalar << 6) | (*p++ & 63);
        }
        if ((count == 1 && scalar < 0x80) || (count == 2 && scalar < 0x800) ||
            (count == 3 && scalar < 0x10000) || scalar > 0x10ffff ||
            (scalar >= 0xd800 && scalar <= 0xdfff)) return 0;
    }
    return 1;
}
static inline int cua_valid_environment(void) {
    extern char **environ;
    const char *allowed[] = {"PATH=/usr/bin:/bin", "LANG=C", "LC_ALL=C", "TZ=UTC"};
    unsigned seen = 0;
    for (size_t i = 0; environ[i]; ++i) {
        if (i >= 4) return 0;
        int found = -1;
        for (int k = 0; k < 4; ++k) if (strcmp(environ[i], allowed[k]) == 0) found = k;
        if (found < 0 || (seen & (1u << found))) return 0;
        seen |= 1u << found;
    }
    return seen == 15;
}
#endif
