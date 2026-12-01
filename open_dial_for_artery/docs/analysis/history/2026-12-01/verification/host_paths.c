#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>

static const char *test_path(const char *path, char *buffer) {
    const char *root = getenv("ARTERY_AUDIT_ROOT");
    if (root != NULL &&
        (!strncmp(path, "/tmp/dial", 9) || !strncmp(path, "/tmp/network_", 13) ||
         !strncmp(path, "/usr/dial", 9) || !strncmp(path, "/usrdata", 8) ||
         !strncmp(path, "/data/ufs", 9) || !strcmp(path, "/opt/conf.ini") ||
         !strcmp(path, "/media/sdcard"))) {
        if (snprintf(buffer, PATH_MAX, "%s%s", root, path) >= PATH_MAX)
            abort();
        return buffer;
    }
    return path;
}

int open(const char *path, int flags, ...) {
    char buffer[PATH_MAX];
    int (*next)(const char *, int, ...) = dlsym(RTLD_NEXT, "open");
    if ((flags & O_CREAT) != 0) {
        va_list args;
        va_start(args, flags);
        int mode = va_arg(args, int);
        va_end(args);
        return next(test_path(path, buffer), flags, mode);
    }
    return next(test_path(path, buffer), flags);
}

FILE *fopen(const char *path, const char *mode) {
    char buffer[PATH_MAX];
    FILE *(*next)(const char *, const char *) = dlsym(RTLD_NEXT, "fopen");
    return next(test_path(path, buffer), mode);
}

int stat(const char *path, struct stat *result) {
    char buffer[PATH_MAX];
    int (*next)(const char *, struct stat *) = dlsym(RTLD_NEXT, "stat");
    return next(test_path(path, buffer), result);
}

int access(const char *path, int mode) {
    char buffer[PATH_MAX];
    int (*next)(const char *, int) = dlsym(RTLD_NEXT, "access");
    return next(test_path(path, buffer), mode);
}

int mkstemp(char *path) {
    char buffer[PATH_MAX];
    int (*next)(char *) = dlsym(RTLD_NEXT, "mkstemp");
    const char *mapped = test_path(path, buffer);
    if (mapped == path)
        return next(path);
    const size_t offset = strlen(mapped) - strlen(path);
    int fd = next(buffer);
    if (fd >= 0)
        strcpy(path, buffer + offset);
    return fd;
}

int rename(const char *src, const char *dst) {
    char src_buffer[PATH_MAX], dst_buffer[PATH_MAX];
    int (*next)(const char *, const char *) = dlsym(RTLD_NEXT, "rename");
    return next(test_path(src, src_buffer), test_path(dst, dst_buffer));
}

int unlink(const char *path) {
    char buffer[PATH_MAX];
    int (*next)(const char *) = dlsym(RTLD_NEXT, "unlink");
    return next(test_path(path, buffer));
}

int connect(int fd, const struct sockaddr *address, socklen_t length) {
    (void)fd;
    (void)address;
    (void)length;
    if (getenv("ARTERY_AUDIT_TCP_OK") != NULL)
        return 0;
    errno = ECONNREFUSED;
    return -1;
}

void sync(void) {}

int system(const char *command) {
    char path[128], buffer[PATH_MAX], unexpected;
    int value;
    if (sscanf(command, "echo %d > %127s %c", &value, path, &unexpected) == 2 &&
        !strcmp(path, "/tmp/network_csq")) {
        FILE *file = fopen(path, "w");
        if (file == NULL)
            return -1;
        fprintf(file, "%d\n", value);
        return fclose(file);
    }
    if (!strcmp(command, "mkdir -p /usr/dial && touch /usr/dial/tz.ini")) {
        FILE *file = fopen(test_path("/usr/dial/tz.ini", buffer), "a");
        return file != NULL ? fclose(file) : -1;
    }
    errno = ENOSYS;
    return -1;
}
