// SPDX-License-Identifier: Apache-2.0
// Queue one local datagram before exec. The guest inherits the receiver on fd 7.
#include <arpa/inet.h>
#include <stdio.h>
#include <sys/socket.h>
#include <unistd.h>

int main(int argc, char **argv) {
    int rx = socket(AF_INET, SOCK_DGRAM, 0), tx = socket(AF_INET, SOCK_DGRAM, 0);
    struct sockaddr_in local = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    socklen_t len = sizeof(local);
    if (argc != 2 || rx < 0 || tx < 0 || bind(rx, (struct sockaddr *)&local, len) ||
        bind(tx, (struct sockaddr *)&local, len) || getsockname(rx, (struct sockaddr *)&local, &len) ||
        sendto(tx, "ABC", 3, 0, (struct sockaddr *)&local, len) != 3 ||
        getsockname(tx, (struct sockaddr *)&local, &len))
        return 8;
    fprintf(stderr, "port=%u\n", ntohs(local.sin_port));
    close(tx);
    if (dup2(rx, 7) < 0) return 9;
    if (rx != 7) close(rx);
    execl(argv[1], argv[1], NULL);
    return 10;
}
