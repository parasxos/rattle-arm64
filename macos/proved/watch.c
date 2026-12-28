// SPDX-License-Identifier: Apache-2.0
// usage: watch DESCRIPTOR PROGRAM [ARGUMENT]...
// Runs a program and writes how it ended to the descriptor: `exit N` or `signal N`. The program is
// traced, so a signal stops it before macOS writes a crash report.
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ptrace.h>
#include <sys/wait.h>
#include <unistd.h>

int main(int count, char **words) {
    if (count < 3) return 2;
    int report = atoi(words[1]);
    pid_t child = fork();
    if (child == 0) {
        close(report);
        if (ptrace(PT_TRACE_ME, 0, 0, 0) == 0) execv(words[2], words + 2);
        _exit(127);
    }
    int status;
    if (child < 0 || waitpid(child, &status, 0) != child) return 2;
    // The first stop is the start of the program itself.
    if (!WIFSTOPPED(status) || WSTOPSIG(status) != SIGTRAP) return 2;
    if (ptrace(PT_CONTINUE, child, (caddr_t)1, 0) || waitpid(child, &status, 0) != child) return 2;
    if (WIFEXITED(status)) return dprintf(report, "exit %d", WEXITSTATUS(status)) < 0;
    int signal = WIFSTOPPED(status) ? WSTOPSIG(status) : WTERMSIG(status);
    if (WIFSTOPPED(status)) {
        ptrace(PT_CONTINUE, child, (caddr_t)1, SIGKILL);
        waitpid(child, &status, 0);
    }
    return dprintf(report, "signal %d", signal) < 0;
}
