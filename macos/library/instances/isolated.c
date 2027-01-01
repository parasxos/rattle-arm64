// SPDX-License-Identifier: Apache-2.0
/* The two archives and the two dylibs deliberately have the same pairs of names. */
#include <assert.h>
#include <dlfcn.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include "blue.h"
#include "gold.h"

enum { COUNT = 4, THREADS = 8 };
struct library {
    void (*start)(void);
    uint64_t (*tally)(uint64_t);
    void (*mark)(uint64_t);
    uint64_t (*ended)(void);
    void *handle;
};

static struct library libs[COUNT] = {
    {blue_start, blue_tally, blue_mark, blue_ended, NULL},
    {gold_start, gold_tally, gold_mark, gold_ended, NULL}
};

static struct library load(const char *path, const char *name) {
    void *handle = dlopen(path, RTLD_LOCAL | RTLD_NOW | RTLD_FIRST);
    if (!handle) fprintf(stderr, "%s\n", dlerror());
    assert(handle);
    char symbol[64];
#define GET(suffix) (snprintf(symbol, sizeof symbol, "%s_" #suffix, name), dlsym(handle, symbol))
    struct library lib = {GET(start), GET(tally), GET(mark), GET(ended), handle};
#undef GET
    assert(lib.start && lib.tally && lib.mark && lib.ended);
    return lib;
}

static atomic_int ready;

static void *race(void *argument) {
    int first = *(int *)argument;
    atomic_fetch_add(&ready, 1);
    while (atomic_load(&ready) != THREADS) sched_yield();
    for (int step = 0; step < COUNT; step++) {
        int i = (first + step) % COUNT;
        struct library lib = libs[i];
        lib.start();
        lib.tally(i + 1);
        lib.mark(100 + i);
    }
    return NULL;
}

/* Only worker threads call the libraries, so all their destructors have run before dlclose. */
static void *observe(void *argument) {
    int count = *(int *)argument;
    for (int i = 0; i < count; i++) {
        struct library lib = libs[i];
        lib.start();
        assert(lib.tally(0) == (uint64_t)THREADS * (i + 1));
        assert(lib.ended() == (uint64_t)THREADS * (100 + i));
    }
    return NULL;
}

int main(int argc, char **argv) {
    assert(argc == 4);
    libs[2] = load(argv[2], "blue");
    libs[3] = load(argv[3], "gold");
    for (int i = 0; i < COUNT; i++)
        for (int j = 0; j < i; j++)
            assert(libs[i].start != libs[j].start && libs[i].tally != libs[j].tally);
    if (!strcmp(argv[1], "early")) {
        blue_start();
        gold_tally(1);
        return 1;
    }
    if (strcmp(argv[1], "race")) {
        void (*arm)(void (*)(void)) = dlsym(RTLD_DEFAULT, "arm_start");
        assert(arm);
        int i = !strcmp(argv[1], "dynamic") ? 2 : 0;
        arm(!strcmp(argv[1], "nested") ? libs[2].start : libs[i].start);
        libs[i].start();
        assert(!strcmp(argv[1], "nested"));
        assert(libs[2].tally(7) == 7 && blue_tally(3) == 3);
        puts("nested start");
        return 0;
    }
    pthread_t workers[THREADS];
    int first[THREADS];
    for (int i = 0; i < THREADS; i++) {
        first[i] = i % COUNT;
        assert(!pthread_create(&workers[i], NULL, race, &first[i]));
    }
    for (int i = 0; i < THREADS; i++) assert(!pthread_join(workers[i], NULL));
    for (int count = COUNT; count >= 2; count--) {
        pthread_t reader;
        assert(!pthread_create(&reader, NULL, observe, &count));
        assert(!pthread_join(reader, NULL));
        if (count > 2) assert(!dlclose(libs[count - 1].handle));
    }
    puts("four totals and four destructor counts");
}
