// SPDX-License-Identifier: Apache-2.0
// Rattle can call ualarm and nanosleep but cannot supply a C function pointer.
// Install a handler without SA_RESTART. Only the test arms the timer.
#include <signal.h>
#include <unistd.h>

static void tick(int number) {
    (void)number;
}

__attribute__((constructor)) static void install_alarm(void) {
    struct sigaction action = {.sa_handler = tick};
    sigset_t alarm;
    sigemptyset(&action.sa_mask);
    sigemptyset(&alarm);
    sigaddset(&alarm, SIGALRM);
    if (sigaction(SIGALRM, &action, NULL) || sigprocmask(SIG_UNBLOCK, &alarm, NULL))
        _exit(70);
}
