#include <signal.h>
#include <string.h>

/* Called only by the dedicated supervisor before its first runtime child. */
__attribute__((visibility("default"))) int cua_probe_reset_sigchld(void) {
    struct sigaction action;
    memset(&action, 0, sizeof action);
    action.sa_handler = SIG_DFL;
    if (sigemptyset(&action.sa_mask) != 0 ||
        sigaction(SIGCHLD, &action, NULL) != 0) return 1;
    struct sigaction observed;
    memset(&observed, 0, sizeof observed);
    if (sigaction(SIGCHLD, NULL, &observed) != 0 ||
        observed.sa_handler != SIG_DFL || observed.sa_flags != 0) return 1;
    for (int sig = 1; sig < NSIG; ++sig) {
        if (sigismember(&observed.sa_mask, sig) != 0) return 1;
    }
    return 0;
}
