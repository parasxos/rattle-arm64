// SPDX-License-Identifier: Apache-2.0
// Check the first differing operations of net/options and paths/tree on Darwin.
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <unistd.h>

static int udp(unsigned address) {
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    struct sockaddr_in local = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(address)};
    if (fd < 0 || bind(fd, (struct sockaddr *)&local, sizeof local)) {
        perror("bind UDP");
        _exit(1);
    }
    return fd;
}

int main(void) {
    int member = udp(INADDR_ANY), sender = udp(INADDR_LOOPBACK);
    struct sockaddr_in group;
    socklen_t len = sizeof group;
    if (getsockname(member, (struct sockaddr *)&group, &len) ||
        inet_pton(AF_INET, "239.1.2.3", &group.sin_addr) != 1)
        return 1;
    if (sendto(sender, "\1", 1, 0, (struct sockaddr *)&group, len) != -1 || errno != EADDRNOTAVAIL)
        return 2;
    puts("multicast EADDRNOTAVAIL");
    close(sender);
    close(member);
    if (open("\xff", O_CREAT | O_WRONLY, 0600) != -1 || errno != EILSEQ)
        return 3;
    int fd = open("z", O_CREAT | O_WRONLY, 0600);
    if (fd < 0 || close(fd))
        return 4;
    puts("ff EILSEQ, z created");
}
