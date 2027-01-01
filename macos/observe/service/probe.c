// SPDX-License-Identifier: Apache-2.0
// Log requests before entering libSystem, then log the actual replies.
// Only the service writes to stdout. Keep errno intact across the log.
#include <crt_externs.h>
#include <dlfcn.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <unistd.h>

static int ours(const void *from) {
    Dl_info info;
    return dladdr(from, &info) && info.dli_fbase == (const void *)_NSGetMachExecuteHeader();
}

static void bytes(const void *buf, size_t count) {
    const unsigned char *p = buf;
    for (size_t i = 0; i < count; ++i) fprintf(stderr, "%02x", p[i]);
    fputc('\n', stderr);
}

static ssize_t receive(int fd, void *buf, size_t count, int flags,
                       struct sockaddr *addr, socklen_t *len) {
    if (!ours(__builtin_return_address(0)))
        return recvfrom(fd, buf, count, flags, addr, len);
    fprintf(stderr, "ask %d %zu %d\n", fd, count, flags);
    ssize_t n = recvfrom(fd, buf, count, flags, addr, len);
    int saved = errno;
    if (n < 0) fprintf(stderr, "receiveError %d\n", saved);
    else if (!n) fputs("shutdown\n", stderr);
    else {
        fputs("packet ", stderr);
        bytes(buf, (size_t)n);
    }
    errno = saved;
    return n;
}

static ssize_t output(int fd, const void *buf, size_t count) {
    if (!ours(__builtin_return_address(0)))
        return write(fd, buf, count);
    fprintf(stderr, "send %d ", fd);
    bytes(buf, count);
    // Shorten the actual host request in selected trials.
    const char *cap = getenv("RELAY_CAP");
    if (cap && count > (size_t)atoi(cap)) count = (size_t)atoi(cap);
    ssize_t n = write(fd, buf, count);
    int saved = errno;
    if (n < 0) fprintf(stderr, "writeError %d\n", saved);
    else fprintf(stderr, "wrote %zd\n", n);
    errno = saved;
    return n;
}

static void finish(int status) {
    if (ours(__builtin_return_address(0))) fprintf(stderr, "exit %d\n", status);
    _exit(status);
}

__attribute__((used, section("__DATA,__interpose"))) static const void *calls[][2] = {
    {(const void *)receive, (const void *)recvfrom},
    {(const void *)output, (const void *)write},
    {(const void *)finish, (const void *)_exit},
};
