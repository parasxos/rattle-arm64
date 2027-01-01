// SPDX-License-Identifier: Apache-2.0
// Loaded into a program with DYLD_INSERT_LIBRARIES: says on file descriptor 2 which of these functions of
// libSystem the program reaches. The declared program calls none of them; std::fs does through the runtime.
#include <dirent.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <sys/stat.h>
#include <unistd.h>

#define SAY(name) write(2, "reached " name "\n", sizeof("reached " name "\n") - 1)

static int my_openat(int folder, const char *path, int flags, ...) {
    va_list more;
    va_start(more, flags);
    int mode = va_arg(more, int);
    va_end(more);
    SAY("openat");
    return openat(folder, path, flags, mode);
}
static int my_fstatat(int folder, const char *path, struct stat *status, int flags) {
    SAY("fstatat");
    return fstatat(folder, path, status, flags);
}
static int my_mkdirat(int folder, const char *path, mode_t mode) {
    SAY("mkdirat");
    return mkdirat(folder, path, mode);
}
static int my_unlinkat(int folder, const char *path, int flags) {
    SAY("unlinkat");
    return unlinkat(folder, path, flags);
}
static DIR *my_fdopendir(int descriptor) {
    SAY("fdopendir");
    return fdopendir(descriptor);
}

static int my_renameat(int from_dir, const char *from, int to_dir, const char *to) {
    SAY("renameat");
    return renameat(from_dir, from, to_dir, to);
}
static int my_symlinkat(const char *target, int folder, const char *path) {
    SAY("symlinkat");
    return symlinkat(target, folder, path);
}
static ssize_t my_readlinkat(int folder, const char *path, char *bytes, size_t count) {
    SAY("readlinkat");
    return readlinkat(folder, path, bytes, count);
}
static int my_futimens(int descriptor, const struct timespec times[2]) {
    SAY("futimens");
    return futimens(descriptor, times);
}

#define INTERPOSE(name) \
    __attribute__((used)) static const struct { const void *new, *old; } pair_##name \
        __attribute__((section("__DATA,__interpose"))) = { (const void *)my_##name, (const void *)name }
INTERPOSE(openat);
INTERPOSE(fstatat);
INTERPOSE(mkdirat);
INTERPOSE(unlinkat);
INTERPOSE(fdopendir);
INTERPOSE(renameat);
INTERPOSE(symlinkat);
INTERPOSE(readlinkat);
INTERPOSE(futimens);
