// SPDX-License-Identifier: Apache-2.0
// What the LLVM modules call. A system call is answered by the Mac port's shim, which is included
// here as it is. Nothing is proved.
#include <stddef.h>
#define main rat_shim_main
#include SHIM
#undef main

const uint64_t rat_entry = 0;

// Where the arguments and the variables lie, as the start code of a Rattle executable records them:
// the strings of both, one after the other, and a list of their addresses with a null after each
// kind.
uint64_t rt_input_bounds[6], rt_input_bytes[1], rt_input_pointers[1];

static int record_inputs(int argc, char **argv, char **envp) {
    size_t size = 0, envc = 0;
    for (int i = 0; i < argc; i++) size += strlen(argv[i]) + 1;
    for (; envp[envc]; envc++) size += strlen(envp[envc]) + 1;
    char *at = malloc(size);
    char **list = calloc(argc + envc + 2, sizeof *list);
    if (at == NULL || list == NULL) return 0;
    rt_input_bounds[0] = (uint64_t)at;
    for (int i = 0; i < argc; i++) {
        list[i] = at;
        at = stpcpy(at, argv[i]) + 1;
    }
    rt_input_bounds[1] = (uint64_t)at;
    for (size_t i = 0; i < envc; i++) {
        list[argc + 1 + i] = at;
        at = stpcpy(at, envp[i]) + 1;
    }
    rt_input_bounds[2] = (uint64_t)at;
    rt_input_bounds[3] = (uint64_t)list;
    rt_input_bounds[4] = (uint64_t)(list + argc + 1);
    rt_input_bounds[5] = (uint64_t)(list + argc + envc + 2);
    return 1;
}

void rattle_main(void *result);

void rt_unbuilt(const char *why) {
    fprintf(stderr, "llvm: called a function that wasn't built: %s\n", why);
    _exit(126);
}

void rt_abort(int kind) {
    fprintf(stderr, "llvm: abort %d\n", kind);
    _exit(101);
}

int64_t rt_syscall(int64_t number, int64_t a, int64_t b, int64_t c, int64_t d, int64_t e, int64_t f) {
    struct frame frame;
    memset(&frame, 0, sizeof frame);
    uint64_t given[6] = {a, b, c, d, e, f};
    memcpy(frame.x, given, sizeof given);
    frame.x[8] = number;
    rat_linux_call(&frame);
    return (int64_t)frame.x[0];
}

// x86-64's behavior for the calls that arm64 has only in another shape. The names and numbers are
// those of the compiler's table, aarch64/runtime/src/calls.rt.
#define FORM_PLAIN 0
#define FORM_CLOCK_GETTIME 1
#define FORM_OPEN 2
#define FORM_OPENAT 3
#define FORM_PIPE2 5
#define FORM_PIPE 6
#define FORM_STAT 8
#define FORM_LSTAT 9
#define FORM_FSTAT 10
#define FORM_NEW_FSTATAT 11
#define FORM_ACCESS 12
#define FORM_MKDIR 13
#define FORM_CHMOD 14
#define FORM_MKNOD 15
#define FORM_CHOWN 16
#define FORM_LCHOWN 17
#define FORM_READLINK 18
#define FORM_RMDIR 19
#define FORM_UNLINK 20
#define FORM_LINK 21
#define FORM_SYMLINK 22
#define FORM_RENAME 23

#define HERE_FD ((int64_t)-100)

// O_DIRECT, O_LARGEFILE, O_DIRECTORY and O_NOFOLLOW sit elsewhere on arm64.
static int64_t open_flags(int64_t x) {
    return (x & ~0x3c000ll) | ((x & 0x4000) << 2) | ((x & 0x8000) << 2) | ((x & 0x10000) >> 2)
        | ((x & 0x20000) >> 2);
}

// arm64's struct stat of 128 bytes becomes x86-64's of 144.
static int64_t status(int64_t number, int64_t a, int64_t b, int64_t flags, int64_t *out) {
    unsigned char from[128];
    int64_t r = number == 80 ? rt_syscall(80, a, (int64_t)from, 0, 0, 0, 0)
        : rt_syscall(79, a, b, (int64_t)from, flags, 0, 0);
    if (r != 0) return r;
    uint64_t *to = (uint64_t *)out;
    uint32_t mode, nlink, ids[2], block;
    memcpy(&mode, from + 16, 4);
    memcpy(&nlink, from + 20, 4);
    memcpy(ids, from + 24, 8);
    memcpy(&block, from + 56, 4);
    memset(to, 0, 144);
    memcpy(to, from, 16);                                  // dev, ino
    to[2] = nlink;
    memcpy((char *)to + 24, &mode, 4);
    memcpy((char *)to + 28, ids, 8);                       // uid, gid
    memcpy(to + 5, from + 32, 8);                          // rdev
    memcpy(to + 6, from + 48, 8);                          // size
    to[7] = block;
    memcpy(to + 8, from + 64, 8);                          // blocks
    memcpy(to + 9, from + 72, 48);                         // three times
    return 0;
}

int64_t rt_call(int64_t form, int64_t n, int64_t a, int64_t b, int64_t c, int64_t d, int64_t e,
                int64_t f) {
    switch (form) {
    case FORM_PLAIN: case FORM_CLOCK_GETTIME: return rt_syscall(n, a, b, c, d, e, f);
    case FORM_OPEN: return rt_syscall(n, HERE_FD, a, open_flags(b), c, 0, 0);
    case FORM_OPENAT: return rt_syscall(n, a, b, open_flags(c), d, 0, 0);
    case FORM_PIPE2: return rt_syscall(n, a, open_flags(b), 0, 0, 0, 0);
    case FORM_PIPE: return rt_syscall(n, a, 0, 0, 0, 0, 0);
    case FORM_STAT: return status(79, HERE_FD, a, 0, (int64_t *)b);
    case FORM_LSTAT: return status(79, HERE_FD, a, 0x100, (int64_t *)b);
    case FORM_FSTAT: return status(80, a, 0, 0, (int64_t *)b);
    case FORM_NEW_FSTATAT: return status(79, a, b, d, (int64_t *)c);
    case FORM_ACCESS: case FORM_MKDIR: case FORM_CHMOD: return rt_syscall(n, HERE_FD, a, b, 0, 0, 0);
    case FORM_MKNOD: case FORM_READLINK: return rt_syscall(n, HERE_FD, a, b, c, 0, 0);
    case FORM_CHOWN: return rt_syscall(n, HERE_FD, a, b, c, 0, 0);
    case FORM_LCHOWN: return rt_syscall(n, HERE_FD, a, b, c, 0x100, 0);
    case FORM_RMDIR: return rt_syscall(n, HERE_FD, a, 0x200, 0, 0, 0);
    case FORM_UNLINK: return rt_syscall(n, HERE_FD, a, 0, 0, 0, 0);
    case FORM_LINK: return rt_syscall(n, HERE_FD, a, HERE_FD, b, 0, 0);
    case FORM_RENAME: return rt_syscall(n, HERE_FD, a, HERE_FD, b, 0, 0);
    case FORM_SYMLINK: return rt_syscall(n, a, HERE_FD, b, 0, 0, 0);
    }
    return -38;
}

void rt_wait(uint32_t *word, uint32_t expected, int64_t nanoseconds) {
    struct timespec time = {nanoseconds / 1000000000, nanoseconds % 1000000000};
    rt_syscall(98, (int64_t)word, 128, expected, nanoseconds == -1 ? 0 : (int64_t)&time, 0, 0);
}

void rt_wake(uint32_t *word, uint32_t count) {
    rt_syscall(98, (int64_t)word, 129, count > 65 ? 65 : count, 0, 0, 0);
}

void *rt_map(uint64_t size) {
    int64_t at = rt_syscall(222, 0, size, 3, 0x22, -1, 0);
    return at < 0 && at > -4096 ? NULL : (void *)at;
}

void rt_unmap(void *at, uint64_t size) { rt_syscall(215, (int64_t)at, size, 0, 0, 0, 0); }

void *rt_remap(void *at, uint64_t size, uint64_t new_size) {
    int64_t to = rt_syscall(216, (int64_t)at, size, new_size, 1, 0, 0);
    return to < 0 && to > -4096 ? NULL : (void *)to;
}

struct start {
    void (*entry)(void *, void *);
    void *argument;
};

static void *started(void *given) {
    struct start start = *(struct start *)given;
    free(given);
    uint64_t nothing;
    start.entry(&nothing, &start.argument);
    return NULL;
}

uint8_t rt_spawn(void (*entry)(void *, void *), void *argument, uint64_t size) {
    struct start *start = malloc(sizeof *start);
    if (start == NULL) return 0;
    *start = (struct start){entry, argument};
    pthread_attr_t attributes;
    pthread_attr_init(&attributes);
    pthread_attr_setdetachstate(&attributes, PTHREAD_CREATE_DETACHED);
    pthread_attr_setstacksize(&attributes, size < (64ull << 20) ? 64ull << 20 : (size + 0xffff) & ~0xffffull);
    pthread_t thread;
    int failed = pthread_create(&thread, &attributes, started, start);
    pthread_attr_destroy(&attributes);
    if (failed) free(start);
    return !failed;
}

// `main` gives nothing, or an exit status in one byte.
static uint64_t exit_status[2];

static void *run_main(void *unused) {
    rattle_main(exit_status);
    return NULL;
}

int main(int argc, char **argv, char **envp) {
    if (!record_inputs(argc, argv, envp)) return 125;
    // A thread of our own, for a large stack: a copy of each value lives there.
    pthread_attr_t attributes;
    pthread_attr_init(&attributes);
    pthread_attr_setstacksize(&attributes, 512ull << 20);
    pthread_t thread;
    if (pthread_create(&thread, &attributes, run_main, NULL) != 0) return 125;
    pthread_join(thread, NULL);
    return *(unsigned char *)exit_status;
}
