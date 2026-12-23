#include "owned_fixture_wire.h"
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <signal.h>
#include <sys/stat.h>

#if !defined(CUA_FIXTURE_VARIANT) || \
    (CUA_FIXTURE_VARIANT != 1 && CUA_FIXTURE_VARIANT != 2)
#error fixed CUA_FIXTURE_VARIANT must equal 1 or 2
#endif

#define CUA_FIXTURE_IDENTIFIER "com.poltava49.computer-use-agent.fixture"
/* Identical metadata for A and B; the two reachable code variants still differ.
 * This is a console Mach-O, not a Cocoa bundle or a GUI application. */
__attribute__((used, section("__TEXT,__info_plist")))
static const char fixture_info[] =
    "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
    "<plist version=\"1.0\"><dict>"
    "<key>CFBundleIdentifier</key><string>" CUA_FIXTURE_IDENTIFIER "</string>"
    "<key>CFBundleVersion</key><string>1</string>"
    "<key>CFBundleShortVersionString</key><string>1.0</string>"
    "</dict></plist>";

static int child_main(int argc, char **argv) {
    if (argc != 4 || !cua_valid_root(argv[3]) || !cua_valid_environment()) return 1;
    int other = strcmp(argv[2], "other") == 0;
    int first = strcmp(argv[1], "stage0") == 0;
    int second = strcmp(argv[1], "stage1") == 0;
    if ((!other && strcmp(argv[2], "same") != 0) || (!first && !second) ||
        (first && CUA_FIXTURE_VARIANT != 1) ||
        (second && other != (CUA_FIXTURE_VARIANT == 2))) return 1;
    char expected[CUA_ROOT_MAX + 16];
    const char *name = first ? "A" : other ? "B" : "A-copy";
    int n = snprintf(expected, sizeof expected, "%s/%s", argv[3], name);
    if (n < 0 || (size_t)n >= sizeof expected || strcmp(argv[0], expected)) return 1;
    struct stat root;
    if (lstat(argv[3], &root) != 0 || !S_ISDIR(root.st_mode)) return 1;
    struct sigaction action;
    memset(&action, 0, sizeof action);
    action.sa_handler = SIG_IGN;
    if (sigemptyset(&action.sa_mask) || sigaction(SIGPIPE, &action, NULL)) return 1;
    double now = cua_now();
    if (now < 0) return 1;
    double deadline = now + 8;
    if (strcmp(argv[1], "stage0") == 0) {
#if CUA_FIXTURE_VARIANT == 1
        if (!cua_frame(CUA_STATUS_FD, CUA_READY0, 1, deadline) ||
            !cua_frame(CUA_CONTROL_FD, CUA_GO, 0, deadline)) return 1;
        char path[CUA_ROOT_MAX + 16];
        int count = snprintf(path, sizeof path, "%s/%s", argv[3],
                             other ? "B" : "A-copy");
        if (count < 0 || (size_t)count >= sizeof path) return 1;
        char *args[] = {path, "stage1", argv[2], argv[3], NULL};
        char *env[] = {"PATH=/usr/bin:/bin", "LANG=C", "LC_ALL=C", "TZ=UTC", NULL};
        execve(path, args, env);
#endif
        return 1;
    }
    if (strcmp(argv[1], "stage1") != 0) return 1;
    if (other != (CUA_FIXTURE_VARIANT == 2)) return 1;
    if (!cua_frame(CUA_STATUS_FD, CUA_READY1, 1, deadline) ||
        !cua_frame(CUA_CONTROL_FD, CUA_EXIT, 0, deadline)) return 1;
    return 0;
}

int main(int argc, char **argv) {
    /* The only inherited nonstandard descriptors are the two fixed pipes. */
    return child_main(argc, argv);
}
