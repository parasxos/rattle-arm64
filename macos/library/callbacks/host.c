// SPDX-License-Identifier: Apache-2.0
/* The main thread owns the connection and registers the SQLite callbacks.
   One fresh pthread at a time executes statements on that connection. */
#include <dlfcn.h>
#include <pthread.h>
#include <sqlite3.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "samples.h"

#define CHECK(test) do { if (!(test)) { \
    fprintf(stderr, "line %d: %s\n", __LINE__, #test); exit(1); \
} } while (0)

struct guest {
    __typeof__(&try_sample_at) sample;
    __typeof__(&try_ended) ended;
    __typeof__(&samples_panic) panic;
};

/* Leave both loaded for the life of the process. Their signal handlers
   and thread keys can still refer to the code after SQLite unregisters. */
static struct guest load(const char *path) {
    void *handle = dlopen(path, RTLD_LOCAL | RTLD_NOW);
    if (!handle) fprintf(stderr, "%s\n", dlerror());
    CHECK(handle);
    __typeof__(&samples_start) start = dlsym(handle, "samples_start");
    struct guest guest = {dlsym(handle, "try_sample_at"), dlsym(handle, "try_ended"),
                          dlsym(handle, "samples_panic")};
    CHECK(start && guest.sample && guest.ended && guest.panic);
    start();
    return guest;
}

struct registration {
    struct guest copies[2];
    pthread_t owner;
    unsigned active, calls, destroyed;
};

static void destroy(void *context) {
    struct registration *reg = context;
    CHECK(pthread_equal(pthread_self(), reg->owner));
    reg->destroyed++;
}

static void sample(sqlite3_context *context, int argc, sqlite3_value **args) {
    struct registration *reg = sqlite3_user_data(context);
    CHECK(!pthread_equal(pthread_self(), reg->owner) && !reg->destroyed && argc == 10);
    reg->calls++;
    if (reg->active == 2) {
        sqlite3_result_error(context, "no guest available", -1);
        return;
    }
    sqlite3_int64 x[10];
    for (int i = 0; i < argc; i++) {
        if (sqlite3_value_type(args[i]) != SQLITE_INTEGER) {
            sqlite3_result_error(context, "expected integer samples", -1);
            return;
        }
        x[i] = sqlite3_value_int64(args[i]);
        if (x[i] < 0 || (i && x[i] > UINT16_MAX)) {
            sqlite3_result_error(context, "invalid sample argument", -1);
            return;
        }
    }

    struct guest *guest = &reg->copies[reg->active];
    uint16_t result = 123;
    if (guest->sample(x[0], x[1], x[2], x[3], x[4], x[5], x[6], x[7], x[8], x[9], &result)) {
        sqlite3_result_int(context, result);
    } else {
        /* No replay. The next invocation will use the spare, if any. */
        CHECK(result == 123);
        const char *why = guest->panic();
        reg->active++;
        sqlite3_result_error(context, why && strstr(why, "index out of bounds")
                                      ? "sample guest panicked" : "sample guest stopped", -1);
    }
}

struct query {
    int index, value;
    const char *error;
};

struct batch {
    sqlite3 *db;
    const struct query *queries;
    size_t count;
};

#define QUERY "SELECT sample_at(?1, 0, 1, 2, 3, 4, 5, 6, 32769, 65535)"

static void *run(void *context) {
    struct batch *batch = context;
    sqlite3_stmt *stmt;
    CHECK(sqlite3_prepare_v2(batch->db, QUERY, -1, &stmt, NULL) == SQLITE_OK);
    for (size_t i = 0; i < batch->count; i++) {
        const struct query *q = &batch->queries[i];
        CHECK(sqlite3_bind_int(stmt, 1, q->index) == SQLITE_OK);
        if (q->error) {
            CHECK(sqlite3_step(stmt) == SQLITE_ERROR);
            CHECK(!strcmp(sqlite3_errmsg(batch->db), q->error));
            CHECK(sqlite3_reset(stmt) == SQLITE_ERROR);
        } else {
            CHECK(sqlite3_step(stmt) == SQLITE_ROW);
            CHECK(sqlite3_column_type(stmt, 0) == SQLITE_INTEGER && sqlite3_column_int(stmt, 0) == q->value);
            CHECK(sqlite3_step(stmt) == SQLITE_DONE);
            CHECK(sqlite3_reset(stmt) == SQLITE_OK);
        }
    }
    CHECK(sqlite3_finalize(stmt) == SQLITE_OK);
    return NULL;
}

static void worker(sqlite3 *db, const struct query *queries, size_t count) {
    struct batch batch = {db, queries, count};
    pthread_t thread;
    CHECK(!pthread_create(&thread, NULL, run, &batch));
    CHECK(!pthread_join(thread, NULL));
}

int main(int argc, char **argv) {
    CHECK(argc == 3);
    sqlite3 *db;
    CHECK(sqlite3_open_v2(":memory:", &db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_FULLMUTEX,
                          NULL) == SQLITE_OK);
    struct registration reg = {.owner = pthread_self()};
    reg.copies[0] = load(argv[1]);
    reg.copies[1] = load(argv[2]);
    CHECK(reg.copies[0].sample != reg.copies[1].sample);
    CHECK(sqlite3_create_function_v2(db, "sample_at", 10, SQLITE_UTF8, &reg, sample, NULL, NULL, destroy)
          == SQLITE_OK);

    const struct query normal[] = {{-1, 0, "invalid sample argument"}, {7, 32769, NULL}, {8, 65535, NULL}};
    worker(db, normal, sizeof normal / sizeof normal[0]);
    uint64_t ended;
    CHECK(reg.active == 0 && reg.copies[0].ended(&ended) && ended == 1);
    CHECK(reg.copies[1].ended(&ended) && ended == 0);

    const struct query recover[] = {{9, 0, "sample guest panicked"}, {8, 65535, NULL}, {7, 32769, NULL}};
    worker(db, recover, sizeof recover / sizeof recover[0]);
    CHECK(reg.active == 1 && !reg.copies[0].ended(&ended));
    CHECK(reg.copies[1].ended(&ended) && ended == 1);

    const struct query exhaust[] = {{9, 0, "sample guest panicked"}, {1, 0, "no guest available"}};
    worker(db, exhaust, sizeof exhaust / sizeof exhaust[0]);
    CHECK(reg.active == 2 && !reg.copies[1].ended(&ended));
    CHECK(reg.calls == 8 && reg.destroyed == 0);
    CHECK(sqlite3_create_function_v2(db, "sample_at", 10, SQLITE_UTF8, NULL, NULL, NULL, NULL, NULL)
          == SQLITE_OK);
    sqlite3_stmt *missing;
    CHECK(reg.destroyed == 1 && sqlite3_prepare_v2(db, QUERY, -1, &missing, NULL) == SQLITE_ERROR);
    CHECK(strstr(sqlite3_errmsg(db), "no such function") && !missing);
    CHECK(sqlite3_close(db) == SQLITE_OK && reg.calls == 8 && reg.destroyed == 1);
    puts("callbacks passed");
    return 0;
}
