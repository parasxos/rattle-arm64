// SPDX-License-Identifier: Apache-2.0
/* Call back into a library while the starting thread makes its first key. */
#include <pthread.h>

static void (*callback)(void);

void arm_start(void (*start)(void)) {
    callback = start;
}

static int create(pthread_key_t *key, void (*drop)(void *)) {
    if (callback) {
        void (*start)(void) = callback;
        callback = NULL;
        start();
    }
    return pthread_key_create(key, drop);
}

__attribute__((used, section("__DATA,__interpose")))
static const struct { const void *put, *for_it; } put_in[] = {{(void *)create, (void *)pthread_key_create}};
