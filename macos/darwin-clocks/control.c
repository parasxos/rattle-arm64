// SPDX-License-Identifier: Apache-2.0
// A second implementation, using SDK types, constants and wait status macros.
#include <errno.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/random.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define CHECK(test) do { if (!(test)) { fprintf(stderr, "failed: %s\n", #test); exit(1); } } while (0)

static long long now(void) {
    struct timespec time;
    CHECK(clock_gettime(CLOCK_MONOTONIC, &time) == 0);
    return time.tv_sec * 1000000000LL + time.tv_nsec;
}

static void clocks(void) {
    long long first = now();
    long long second = now();
    CHECK(second >= first);
    puts("never back true");
    struct timespec rest = {.tv_nsec = 20000000}, left;
    CHECK(nanosleep(&rest, NULL) == 0);
    CHECK(now() - second >= rest.tv_nsec);
    puts("sleep Ok(0)\n20 ms later true");
    CHECK(clock_gettime(999, &left) == -1 && errno == EINVAL);
    printf("no such clock Err(%d)\n", errno);
    rest.tv_nsec = 1000000000;
    CHECK(nanosleep(&rest, NULL) == -1 && errno == EINVAL);
    printf("too many nanoseconds Err(%d)\n", errno);

    // Repeating until cancelled, so a first tick before the sleep is harmless.
    rest = (struct timespec){.tv_sec = 2};
    ualarm(20000, 20000);
    int result = nanosleep(&rest, &left);
    int error = errno;
    ualarm(0, 0);
    CHECK(result == -1 && error == EINTR);
    CHECK(left.tv_sec >= 0 && left.tv_sec < 2 && left.tv_nsec >= 0 && left.tv_nsec < 1000000000);
    CHECK(left.tv_sec || left.tv_nsec);
    printf("interrupted sleep Err(%d) valid remainder true\n", error);
}

static void entropy(void) {
    unsigned char a[257] = {0}, b[257] = {0};
    CHECK(getentropy(a, 256) == 0 && getentropy(b, 256) == 0);
    CHECK(memcmp(a, b, 256) && !a[256] && !b[256]);
    puts("entropy 256 distinct and bounded true");
    CHECK(getentropy(a, sizeof(a)) == -1);
    printf("entropy 257 Err(%d)\n", errno);
}

static sigset_t mask(void) {
    sigset_t current;
    CHECK(sigprocmask(SIG_SETMASK, NULL, &current) == 0);
    return current;
}

static int child(void) {
    const char *value = getenv("CLOCK_CHILD");
    if (!value || strcmp(value, "a b=c") || getenv("CLOCK_PARENT")) return 1;
    sigset_t current = mask();
    return sigismember(&current, SIGUSR1) == 1 ? 42 : 2;
}

static void spawn(char *self) {
    sigset_t set, old;
    sigemptyset(&set);
    sigaddset(&set, SIGUSR1);
    CHECK(sigprocmask(SIG_BLOCK, &set, &old) == 0);
    pid_t pid;
    char *args[] = {self, "child", NULL};
    char *env[] = {"CLOCK_CHILD=a b=c", NULL};
    CHECK(getenv("CLOCK_PARENT") != NULL);
    CHECK(posix_spawn(&pid, self, NULL, NULL, args, env) == 0);
    CHECK(sigprocmask(SIG_SETMASK, &old, NULL) == 0 && mask() == old);
    int status;
    CHECK(waitpid(pid, &status, 0) == pid && WIFEXITED(status) && WEXITSTATUS(status) == 42);
    printf("spawn environment and mask exit %d restored true\n", WEXITSTATUS(status));
}

static void raised(int held) {
    sigset_t set;
    sigemptyset(&set);
    sigaddset(&set, SIGUSR1);
    pid_t pid = fork();
    CHECK(pid >= 0);
    if (!pid) {
        sigset_t pending;
        int taken;
        if (sigprocmask(held ? SIG_BLOCK : SIG_UNBLOCK, &set, NULL) || raise(SIGUSR1))
            _exit(1);
        if (!held || sigpending(&pending) || !sigismember(&pending, SIGUSR1))
            _exit(2);
        if (sigwait(&set, &taken) || taken != SIGUSR1)
            _exit(3);
        if (sigpending(&pending) || sigismember(&pending, SIGUSR1))
            _exit(4);
        _exit(0);
    }
    int status;
    CHECK(waitpid(pid, &status, 0) == pid);
    int again;
    CHECK(waitpid(pid, &again, 0) == -1 && errno == ECHILD);
    printf("waited again Err(%d)\n", errno);
    if (held) {
        CHECK(WIFEXITED(status));
        printf("held: exit %d signal 0\n", WEXITSTATUS(status));
    } else {
        CHECK(WIFSIGNALED(status));
        printf("not held: exit 0 signal %d\n", WTERMSIG(status));
    }
}

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "child")) return child();
    clocks();
    entropy();
    spawn(argv[0]);
    raised(1);
    raised(0);
    sigset_t set;
    sigemptyset(&set);
    sigaddset(&set, SIGUSR1);
    CHECK(sigprocmask(99, &set, NULL) == -1 && errno == EINVAL);
    printf("no such way to change the mask Err(%d)\n", errno);
    CHECK(kill(getpid(), 99) == -1 && errno == EINVAL);
    printf("no such signal Err(%d)\n", errno);
    return 0;
}
