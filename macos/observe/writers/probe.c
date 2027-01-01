// SPDX-License-Identifier: Apache-2.0
// Observe the executable's calls at libSystem. Stdout carries only the log.
#include <crt_externs.h>
#include <dlfcn.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t turn = PTHREAD_COND_INITIALIZER;
static size_t index_next;

static int ours(const void *from) {
    Dl_info info;
    return dladdr(from, &info) && info.dli_fbase == (const void *)_NSGetMachExecuteHeader();
}

// For selected trials, choose the next writer by the first byte it offers.
// An exhausted schedule holds any later writer until the process dies.
static void wait_for(const char *order, unsigned char step) {
    while (!order[index_next] || order[index_next] != step)
        pthread_cond_wait(&turn, &lock);
    ++index_next;
}

static ssize_t observe(int fd, const void *buf, size_t count) {
    if (!ours(__builtin_return_address(0)))
        return write(fd, buf, count);
    const unsigned char *p = buf;
    const char *order = getenv("WRITERS_ORDER");
    pthread_mutex_lock(&lock);
    size_t take = count;
    if (order && count) {
        wait_for(order, p[0]);
        if (count == 2) take = 1;
        if (count == 17) take = 10; // panicked: |worker\n
    }
    ssize_t n = write(fd, buf, take);
    printf("%c %d %zd ", pthread_main_np() ? 'P' : 'W', fd, n);
    for (size_t i = 0; i < count; ++i) printf("%02x", p[i]);
    putchar('\n');
    fflush(stdout);
    pthread_cond_broadcast(&turn);
    pthread_mutex_unlock(&lock);
    return n;
}

static void end_thread(void *value) {
    if (ours(__builtin_return_address(0))) {
        const char *order = getenv("WRITERS_ORDER");
        pthread_mutex_lock(&lock);
        if (order) wait_for(order, 'E');
        printf("thread %d\n", pthread_main_np());
        fflush(stdout);
        pthread_cond_broadcast(&turn);
        pthread_mutex_unlock(&lock);
    }
    pthread_exit(value);
}

static void end_process(int status) {
    if (ours(__builtin_return_address(0))) {
        pthread_mutex_lock(&lock);
        printf("exit %d %d\n", pthread_main_np(), status);
        fflush(stdout);
        // Keep the lock until process exit.
    }
    _exit(status);
}

__attribute__((used, section("__DATA,__interpose"))) static const void *calls[][2] = {
    {(const void *)observe, (const void *)write},
    {(const void *)end_thread, (const void *)pthread_exit},
    {(const void *)end_process, (const void *)_exit},
};
