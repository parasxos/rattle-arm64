// SPDX-License-Identifier: Apache-2.0
#include <stddef.h>
#include <stdint.h>

// Natural subtraction, defined for every pair. No read through an integer.
uintptr_t declared_pair(uintptr_t address, size_t length) {
    return address > length ? address - length : 0;
}
