// SPDX-License-Identifier: Apache-2.0
#include <stddef.h>
#include <stdint.h>

// Only the leading n bytes belong to this slice. No borrowed address
// crosses the boundary and no reference to the copy escapes the call.
static uint64_t encode(const uint8_t *bytes, size_t n) {
    uint64_t result = n << 16;
    if (n > 0) result += (uint64_t)bytes[0] << 8;
    if (n > 1) result += bytes[1];
    return result;
}

uint64_t declared_chunk(uint8_t n, uint8_t a, uint8_t b) {
    const uint8_t bytes[] = {a, b};
    return n <= sizeof bytes ? encode(bytes, n) : 0;
}
