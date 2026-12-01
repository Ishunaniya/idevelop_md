#define _DEFAULT_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <pty.h>
#include <stdio.h>
#include <string.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

int Ql_SendATQuery(int fd, const char *cmd, long timeout_ms, char *response, size_t len);
int Ql_SendAT(int fd, char *cmd, char *final, long timeout_ms, char *response);

enum scenario { SPLIT_FINAL, ERROR_RESULT, TRICKLE, BUFFER_FULL, SPLIT_ONLY };
struct modem {
    int fd;
    enum scenario scenario;
};

static void send_part(int fd, const char *reply) {
    size_t length = strlen(reply);
    assert(write(fd, reply, length) == (ssize_t)length);
}

static void *respond(void *context) {
    const struct modem *m = context;
    struct pollfd watch = {m->fd, POLLIN, 0};
    char request[32];
    assert(poll(&watch, 1, 2000) == 1);
    ssize_t n = read(m->fd, request, sizeof(request));
    assert(n == 8 && memcmp(request, "AT+ABC\r\n", 8) == 0);

    if (m->scenario == SPLIT_FINAL || m->scenario == SPLIT_ONLY) {
        send_part(m->fd, m->scenario == SPLIT_FINAL ? "\r\n+ABC: embedded ERROR text\r\nO" : "\r\n+ABC: value\r\nO");
        usleep(50000);
        send_part(m->fd, "K\r\n");
    } else if (m->scenario == ERROR_RESULT) {
        send_part(m->fd, "\r\n+CME ERROR: 10\r\n");
    } else if (m->scenario == TRICKLE) {
        for (int i = 0; i < 7; i++) {
            send_part(m->fd, "10");
            usleep(40000);
        }
        send_part(m->fd, "\r\nOK\r\n");
    } else {
        send_part(m->fd, "\r\n+ABC: too long to fit in the short buffer\r\nOK\r\n");
    }
    return NULL;
}

static double ms_since(struct timespec start) {
    struct timespec now;
    assert(clock_gettime(CLOCK_MONOTONIC, &now) == 0);
    return (now.tv_sec - start.tv_sec) * 1000.0 + (now.tv_nsec - start.tv_nsec) / 1000000.0;
}

static void run_case(enum scenario scenario, int query, int expected, long deadline) {
    int owner, client;
    assert(openpty(&owner, &client, NULL, NULL, NULL) == 0);
    struct termios term;
    assert(tcgetattr(client, &term) == 0);
    cfmakeraw(&term);
    assert(tcsetattr(client, TCSANOW, &term) == 0);
    assert(fcntl(client, F_SETFL, fcntl(client, F_GETFL) | O_NONBLOCK) == 0);
    struct modem modem = {owner, scenario};
    pthread_t thread;
    assert(pthread_create(&thread, NULL, respond, &modem) == 0);
    struct timespec start;
    assert(clock_gettime(CLOCK_MONOTONIC, &start) == 0);
    char response[1024] = {0};
    int rc = query ? Ql_SendATQuery(client, "AT+ABC", deadline, response, scenario == BUFFER_FULL ? 12 : sizeof(response))
                   : Ql_SendAT(client, "AT+ABC", "OK", deadline, response);
    const double elapsed = ms_since(start);
    assert(pthread_join(thread, NULL) == 0);
    close(client);
    close(owner);
    assert(rc == expected);
    if (query && scenario == SPLIT_FINAL)
        assert(strstr(response, "embedded ERROR text") && strstr(response, "\r\nOK\r\n"));
    if (scenario == TRICKLE)
        assert(elapsed >= 80.0 && elapsed < 255.0 && !strstr(response, "\r\nOK\r\n"));
    if (scenario == SPLIT_ONLY)
        assert(elapsed >= 180.0 && !response[0]);
    if (!query && scenario == SPLIT_FINAL)
        assert(strstr(response, "embedded ERROR text"));
    if (scenario == BUFFER_FULL)
        assert(response[11] == '\0');
    printf("scenario=%d query=%d rc=%d elapsed=%.1fms\n", scenario, query, rc, elapsed);
}

int main(void) {
    run_case(SPLIT_FINAL, 1, 0, 400);
    run_case(ERROR_RESULT, 1, 1, 400);
    run_case(TRICKLE, 1, 1, 120);
    run_case(BUFFER_FULL, 1, -1, 400);
    run_case(SPLIT_FINAL, 0, 1, 160);
    run_case(SPLIT_ONLY, 0, 1, 160);
    puts("6 AT transport cases passed");
}
