#!/usr/bin/env python3
"""Compile real SIM recovery handlers with host SDK stubs; no modem required.

Use --source with an older dial.c to verify that the regression fails before
the fix. This tests application control flow, not the closed-source SDK.
"""

import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile


def function(source, signature):
    start = source.index(signature)
    opening = source.index("{", start)
    # Ignore braces in C comments and literals when finding the closing brace.
    tokens = re.compile(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|'
                        r"'(?:\\.|[^'\\])*'|[{}]", re.S)
    depth = 0
    for token in tokens.finditer(source, opening):
        if token.group() == "{":
            depth += 1
        elif token.group() == "}":
            depth -= 1
            if depth == 0:
                return source[start:token.end()]
    raise ValueError(f"Unclosed function: {signature}")


def handler(source, name, following):
    start = source.index(f"        case {name}:")
    end = source.index(f"        case {following}:", start)
    return source[start:end]


STUBS = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#define SEAS_LOG_INFO(...) ((void)0)
#define SEAS_LOG_DEBUG(...) ((void)0)
#define SEAS_LOG_ERROR(...) ((void)0)
#define AUTO_REDIAL
#define QL_DATA_CALL_ERROR_NONE 0
#define QL_DATA_CALL_TYPE_IPV4 4
#define TCP_TEST_INTERVAL_SECONDS 60
#define TCP_FAIL_THRESHOLD 3
#define DIAL_TIMEOUT_SECONDS 60
#define SIM_FALLBACK_RETRY_SEC 300
#define NW_TCP_TEST_HOST "18.196.0.17"
#define NW_TCP_TEST_PORT 22
#define NW_TCP_TEST_TIMEOUT_SEC 5
#define NETWORK_TYPE_ROAMLINK 2
enum { NET_POLICY_PREFER_ROAMLINK=1, NET_POLICY_PREFER_SIM=2,
       NET_POLICY_FORCE_ROAMLINK=3, NET_POLICY_FORCE_SIM=4 };
enum { dial_stat_reg_check, dial_stat_start_call, dial_stat_wait_for_connect,
       dial_stat_net_connected, dial_stat_roamlink_starting };
typedef int ql_data_call_error_e;
typedef struct { int profile_idx, ip_family; bool reconnect; } ql_data_call_s;
typedef struct {
    bool is_func_called, license_pending, roamlink_available;
    int profile_idx, dial_st, network_select, tcp_fail_count, roamlink_fail_count;
    struct timespec dial_timer, tcp_test_timer, sim_fallback_timer;
    struct timespec roamlink_timer, roamlink_fallback_timer;
    uint64_t u64_if_rx_packets;
    char *p_ifname;
    void *p_apn_obj;
    int smd_fd;
} dial_mng_t;
static int init_calls, start_calls, stop_calls, tcp_calls, service_starts;
static int stop_result, start_result, connected=1;
static bool tcp_ok=true;
static char events[64];
static size_t event_count;
static const char *stop_reason;
static char g_dial_version_str[]="test";
static void event(char value) { assert(event_count<sizeof(events)); events[event_count++]=value; }
static void dial_data_call_state_callback(void) {}
static void pending_stop_clear(void) {}
static void pending_stop_set(const char *reason, int profile, int family) {
    (void)profile; (void)family; stop_reason=reason;
}
static void roamlink_shutdown_owned_master(const char *reason) { (void)reason; }
static int QL_Data_Call_Init(void (*callback)(void)) {
    (void)callback; ++init_calls; event('I'); return 0;
}
static int QL_Data_Call_Start(ql_data_call_s *call, ql_data_call_error_e *error) {
    (void)error; assert(call->profile_idx==1 && call->reconnect);
    ++start_calls; event('S'); return start_result;
}
static int QL_Data_Call_Stop(int profile, int family, ql_data_call_error_e *error) {
    (void)error; assert(profile==1 && family==QL_DATA_CALL_TYPE_IPV4);
    ++stop_calls; event('T'); return stop_result;
}
static int nw_get_connect_state(int profile) { assert(profile==1); return connected; }
static void nw_mark_network_status(int status) { (void)status; }
static bool nw_get_if_statistics_rx_packets(uint64_t *rx, const char *name) {
    (void)name; *rx=100; return true;
}
static bool nw_tcp_connectivity_test(const char *host, int port, int timeout) {
    (void)host; (void)port; (void)timeout; ++tcp_calls; return tcp_ok;
}
static void apn_obj_free(void **object) { *object=NULL; }
static void roamlink_start_master(void) {}
static void roamlink_mark_network_type(int type) { (void)type; }
static void roamlink_start_service(int fd) { (void)fd; ++service_starts; }
static void dial_status_update(dial_mng_t *m, const char *version, const struct timespec *now) {
    (void)m; (void)version; (void)now;
}
static void test_sleep(unsigned seconds) { (void)seconds; }
#define sleep test_sleep
'''


CHECKS = r'''
static dial_mng_t initial_connection(void) {
    init_calls=start_calls=stop_calls=tcp_calls=service_starts=0;
    stop_result=start_result=0; connected=1; tcp_ok=true;
    event_count=0; stop_reason=NULL;
    dial_mng_t m={.is_func_called=true, .profile_idx=1,
        .network_select=NET_POLICY_FORCE_SIM, .dial_st=dial_stat_start_call,
        .dial_timer={1000,0}, .tcp_test_timer={1000,0},
        .u64_if_rx_packets=100};
    run_start(&m, (struct timespec){1000,0});
    assert(m.dial_st==dial_stat_wait_for_connect && !m.is_func_called);
    assert(init_calls==1 && start_calls==1 && stop_calls==0);
    m.dial_st=dial_stat_net_connected;
    return m;
}
static void check_redial(dial_mng_t *m) {
    assert(m->dial_st==dial_stat_reg_check && m->is_func_called);
    assert(stop_calls==1 && stop_reason!=NULL);
    assert(m->dial_timer.tv_sec==1061);
    /* Registration/APN succeed; exercise the actual start_call handler next. */
    m->dial_st=dial_stat_start_call;
    run_start(m, (struct timespec){1062,0});
    assert(m->dial_st==dial_stat_wait_for_connect && !m->is_func_called);
    assert(init_calls==2 && start_calls==2);
    assert(event_count==5 && events[2]=='T' && events[3]=='I' && events[4]=='S');
    assert(!dail_start_data_call(m));
    assert(init_calls==2 && start_calls==2); /* gate still prevents duplicate Start */
}
int main(void) {
    const struct timespec now={1061,0};
    dial_mng_t m=initial_connection();
    tcp_ok=false; m.tcp_fail_count=2;
    run_connected(&m, now); check_redial(&m);
    puts("PASS: force-SIM third TCP failure stops old call and starts a new call");

    m=initial_connection(); tcp_ok=false; m.tcp_fail_count=2; m.license_pending=true;
    run_connected(&m, now); check_redial(&m);
    assert(service_starts==0);
    puts("PASS: license-pending TCP recovery redials SIM without switching channel");

    /* Deliberately diverge the timers to exercise the defensive RX branch.
     * Normal TCP checks refresh both timers, so this is not a field replay. */
    m=initial_connection(); m.tcp_test_timer=now;
    run_connected(&m, now); check_redial(&m);
    assert(tcp_calls==0);
    puts("PASS: RX timeout stops old call and reopens the redial gate");

    m=initial_connection(); tcp_ok=false;
    run_connected(&m, now);
    assert(m.dial_st==dial_stat_net_connected && !m.is_func_called && stop_calls==0);
    assert(m.tcp_fail_count==1);
    run_connected(&m, (struct timespec){1122,0});
    assert(m.dial_st==dial_stat_net_connected && stop_calls==0 && m.tcp_fail_count==2);
    puts("PASS: first and second TCP failures do not stop or redial the call");

    m=initial_connection(); run_connected(&m, now);
    assert(m.dial_st==dial_stat_net_connected && !m.is_func_called && stop_calls==0);
    puts("PASS: healthy connection keeps its existing call");

    m=initial_connection();
    long seconds=1000;
    for(int tick=0; tick<1000; ++tick) {
        seconds+=(tick%7)+1;
        /* No RX growth; two probe failures followed by a success. */
        tcp_ok=(tcp_calls%3==2);
        run_connected(&m, (struct timespec){seconds,0});
        assert(m.dial_st==dial_stat_net_connected && stop_calls==0);
        assert(m.dial_timer.tv_sec>=m.tcp_test_timer.tv_sec);
    }
    assert(tcp_calls>50);
    puts("PASS: normal TCP timer refresh prevents idle-RX redials over repeated loops");

    m=initial_connection(); connected=0;
    run_connected(&m, now);
    assert(m.dial_st==dial_stat_reg_check && m.is_func_called);
    m.dial_st=dial_stat_start_call; run_start(&m, now);
    assert(m.dial_st==dial_stat_wait_for_connect && start_calls==2);
    puts("PASS: existing disconnected-call recovery still starts again");

    for(int policy=NET_POLICY_PREFER_ROAMLINK; policy<=NET_POLICY_PREFER_SIM; ++policy) {
        m=initial_connection(); m.network_select=policy; tcp_ok=false; m.tcp_fail_count=2;
        run_connected(&m, now);
        assert(m.dial_st==dial_stat_roamlink_starting && service_starts==1 && stop_calls==1);
        assert(init_calls==1 && start_calls==1);
    }
    puts("PASS: policy 1/2 TCP failures retain their Roamlink switch behavior");

    for(int policy=NET_POLICY_PREFER_ROAMLINK; policy<=NET_POLICY_PREFER_SIM; ++policy) {
        m=initial_connection(); m.network_select=policy; m.tcp_test_timer=now;
        run_connected(&m, now); check_redial(&m);
        assert(service_starts==0);
    }
    puts("PASS: RX recovery in policy 1/2 redials SIM without starting Roamlink");

    m=initial_connection(); m.network_select=NET_POLICY_PREFER_ROAMLINK;
    m.roamlink_available=true; m.sim_fallback_timer.tv_sec=500;
    run_connected(&m, now);
    assert(m.dial_st==dial_stat_roamlink_starting && service_starts==1 && stop_calls==1);
    assert(start_calls==1);
    puts("PASS: healthy SIM fallback still returns to preferred Roamlink");

    m=initial_connection(); tcp_ok=false; m.tcp_fail_count=2; stop_result=-1;
    run_connected(&m, now);
    assert(m.is_func_called && m.dial_st==dial_stat_reg_check);
    m.dial_st=dial_stat_start_call; start_result=-1; run_start(&m, now);
    assert(m.is_func_called && m.dial_st==dial_stat_start_call && start_calls==2);
    start_result=0; run_start(&m, now);
    assert(!m.is_func_called && m.dial_st==dial_stat_wait_for_connect && start_calls==3);
    puts("PASS: Stop/Start errors do not permanently close the redial gate");
    return 0;
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path,
                        default=Path(__file__).resolve().parents[1] / "src/dial/dial.c")
    args = parser.parse_args()
    source = args.source.read_text()
    code = STUBS
    for signature in ("struct timespec diff(", "bool dail_start_data_call(",
                      "bool dail_stop_data_call("):
        code += "\n" + function(source, signature) + "\n"
    code += """
static void run_connected(dial_mng_t *p_dial_mng, struct timespec cur_timer) {
    struct timespec dif_timer;
    switch(p_dial_mng->dial_st) {
""" + handler(source, "dial_stat_net_connected", "dial_stat_list_oper") + "default: break; }\n}\n"
    code += """
static void run_start(dial_mng_t *p_dial_mng, struct timespec cur_timer) {
    switch(p_dial_mng->dial_st) {
""" + handler(source, "dial_stat_start_call", "dial_stat_wait_for_connect") + "default: break; }\n}\n"
    code += CHECKS
    with tempfile.TemporaryDirectory(prefix="dial-redial-test-") as directory:
        c_file = Path(directory) / "test.c"
        binary = Path(directory) / "test"
        c_file.write_text(code)
        subprocess.run(shlex.split(os.environ.get("CC", "cc")) +
                       ["-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                        str(c_file), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    main()
