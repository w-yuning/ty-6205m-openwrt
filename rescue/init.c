// SPDX-License-Identifier: GPL-2.0-only
/*
 * Key-only RAM rescue candidate for the TY-6205M.
 * Independent RAM-only init; hardware boot is not yet verified.
 * No fixed host address, password,
 * diagnostic destination, NAND mounting/writing, or default network route.
 */
#include <arpa/inet.h>
#include <errno.h>
#include <net/if.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

#ifndef RESCUE_IFACE
#error Supply the authorized isolated interface at build time
#endif
#ifndef RESCUE_ADDR
#error Supply an isolated IPv4 address at build time
#endif
#ifndef RESCUE_MASK
#error Supply an isolated IPv4 netmask at build time
#endif

static void idle_forever(void) {
    for (;;) pause();
}

static int configure(const char *name, const char *address, const char *mask) {
    int s = socket(AF_INET, SOCK_DGRAM, 0), rc = -1;
    struct ifreq req;
    struct sockaddr_in *sin;
    if (s < 0) return -1;
    memset(&req, 0, sizeof(req));
    strncpy(req.ifr_name, name, sizeof(req.ifr_name)-1);
    sin = (struct sockaddr_in *)&req.ifr_addr;
    sin->sin_family = AF_INET;
    if (inet_pton(AF_INET, address, &sin->sin_addr) != 1 ||
        ioctl(s, SIOCSIFADDR, &req) != 0) goto done;
    sin = (struct sockaddr_in *)&req.ifr_netmask;
    sin->sin_family = AF_INET;
    if (inet_pton(AF_INET, mask, &sin->sin_addr) != 1 ||
        ioctl(s, SIOCSIFNETMASK, &req) != 0 ||
        ioctl(s, SIOCGIFFLAGS, &req) != 0) goto done;
    req.ifr_flags |= IFF_UP;
    if (ioctl(s, SIOCSIFFLAGS, &req) != 0) goto done;
    rc = 0;
done:
    close(s);
    return rc;
}

static int ram_mount(const char *src, const char *where, const char *type) {
    if (mount(src, where, type, 0, "") == 0 || errno == EBUSY) return 0;
    return -1;
}

int main(void) {
    char bind_address[64];
    pid_t child;
    int ready = 0;
    if (ram_mount("proc", "/proc", "proc") ||
        ram_mount("sysfs", "/sys", "sysfs") ||
        ram_mount("devtmpfs", "/dev", "devtmpfs")) {
        fprintf(stderr, "rescue: failed RAM pseudo-filesystem setup\n");
        idle_forever();
    }
    mkdir("/dev/pts", 0755);
    if (ram_mount("devpts", "/dev/pts", "devpts")) {
        fprintf(stderr, "rescue: failed devpts setup\n");
        idle_forever();
    }
    if (access("/etc/dropbear/authorized_keys", R_OK) != 0 ||
        access("/root/.ssh/authorized_keys", R_OK) != 0) {
        fprintf(stderr, "rescue: no supplied public key; network login disabled\n");
        idle_forever();
    }
    (void)configure("lo", "127.0.0.1", "255.0.0.0");
    for (int attempt = 0; attempt < 30; attempt++) {
        if (configure(RESCUE_IFACE, RESCUE_ADDR, RESCUE_MASK) == 0) {
            ready = 1;
            break;
        }
        sleep(1);
    }
    if (!ready) {
        fprintf(stderr, "rescue: specified interface unavailable; no fallback interface opened\n");
        idle_forever();
    }
    snprintf(bind_address, sizeof(bind_address), "%s:22", RESCUE_ADDR);
    fprintf(stderr, "rescue: starting isolated, public-key-only SSH on requested interface\n");
    child = fork();
    if (child == 0) {
        execl("/usr/sbin/dropbear", "dropbear", "-F", "-E", "-R",
              "-s", "-g", "-j", "-k", "-p", bind_address,
              "-P", "/tmp/dropbear.pid", (char *)NULL);
        _exit(127);
    }
    if (child < 0) idle_forever();
    /* PID 1 reaps children; no watchdog, automatic reset, or flash action. */
    for (;;) {
        int status;
        pid_t done = waitpid(-1, &status, 0);
        if (done == child) {
            fprintf(stderr, "rescue: SSH stopped; no automatic reboot\n");
            idle_forever();
        }
        if (done < 0 && errno != EINTR) idle_forever();
    }
}
