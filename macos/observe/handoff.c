// SPDX-License-Identifier: Apache-2.0
// Observe the installed shim at its libSystem calls. Only for overlap.rt.
#include <crt_externs.h>
#include <dlfcn.h>
#include <os/os_sync_wait_on_address.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

static int ours(const void *from) {
    Dl_info info;
    return dladdr(from, &info) && info.dli_fbase == (const void *)_NSGetMachExecuteHeader();
}

// No wrapper around the child or shared log buffer. The child has not yet
// resumed the guest when it installs this frame. The job still belongs to it.
static void sample(const char *event, const void *frame, uintptr_t pc, uintptr_t context) {
    uint64_t f[20], job[6], source, target;
    uint32_t done;
    memcpy(f, frame, sizeof f);  // x0..x15, nzcv, lr, sp, back in gate.s
    memcpy(&target, (const void *)(f[5] - 8), sizeof target);  // ldur x9,[x6,#-8] before blr
    memcpy(job, (const void *)f[4], sizeof job);
    memcpy(&source, (const void *)job[0], sizeof source);
    memcpy(&done, (const void *)job[1], sizeof done);
    uintptr_t base = (uintptr_t)_NSGetMachExecuteHeader();
    fprintf(stderr, "%s %lx %lx %p %llx %llx %llx %llx %llx %llx %llx %llx"
            " %llx %llx %llx %llx %llx %llx %llx %x %llx\n",
            event, pc - base, context, frame, f[0], f[1], f[4], f[5] - base,
            f[8], f[18], f[19] - base, f[3], job[0], job[1], job[2],
            job[3], job[4], job[5], source, done, target - base);
}

static int create(pthread_t *thread, const pthread_attr_t *attr, void *(*run)(void *), void *frame) {
    void *back = __builtin_return_address(0);
    if (ours(back))
        sample("create", frame, (uintptr_t)back, (uintptr_t)run - (uintptr_t)_NSGetMachExecuteHeader());
    return pthread_create(thread, attr, run, frame);
}

// Darwin thread IDs are also what LLDB reports for the stopped thread.
static uint64_t thread_id(void) {
    uint64_t id;
    return pthread_threadid_np(NULL, &id) ? 0 : id;
}

static int adopt(pthread_key_t key, const void *frame) {
    int result = pthread_setspecific(key, frame);
    void *back = __builtin_return_address(0);
    if (!result && !pthread_main_np() && ours(back))
        sample("adopt", frame, (uintptr_t)back, (uintptr_t)thread_id());
    return result;
}

static int wake(void *at, size_t bytes, os_sync_wake_by_address_flags_t flags) {
    // The guest may already have freed the flag. Never dereference it here.
    if (!pthread_main_np() && ours(__builtin_return_address(0)))
        fprintf(stderr, "wake %llx %p %zx\n", thread_id(), at, bytes);
    return os_sync_wake_by_address_all(at, bytes, flags);
}

__attribute__((used, section("__DATA,__interpose"))) static const void *calls[][2] = {
    {(const void *)create, (const void *)pthread_create},
    {(const void *)adopt, (const void *)pthread_setspecific},
    {(const void *)wake, (const void *)os_sync_wake_by_address_all},
};
