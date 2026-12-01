#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "cc_deque.h"
#include "ql_wwan_v2.h"
#include "dial.h"
#include "seas_log.h"

extern void dial_data_call_state_callback(ql_data_call_state_s *state);
extern bool dail_start_data_call(dial_mng_t *manager);
extern bool dail_stop_data_call(int profile, const char *reason);
extern bool parse_oper_list_info(CC_Deque *queue, char *response);

static struct timespec current;
static int next_stop_result;
static int published;

int __real_clock_gettime(clockid_t clock, struct timespec *value);
int __wrap_clock_gettime(clockid_t clock, struct timespec *value) {
    if (clock != CLOCK_MONOTONIC)
        return __real_clock_gettime(clock, value);
    *value = current;
    return 0;
}

int __wrap_QL_Data_Call_Stop(char profile, ql_data_call_ip_family_e type, ql_data_call_error_e *error) {
    assert(profile == 1 && type == QL_DATA_CALL_TYPE_IPV4 && error != NULL);
    return next_stop_result;
}

void __wrap_nw_mark_network_status(int online) {
    published = online;
}

static void at(time_t seconds, long ns) {
    current = (struct timespec){seconds, ns};
}

static void callback(const char *label, int profile, ql_data_call_ip_family_e type, ql_data_call_state_e state) {
    printf("ASSERT_EVENT %s\n", label);
    ql_data_call_state_s event = {0};
    event.state = state;
    event.profile_idx = profile;
    event.ip_family = type;
    dial_data_call_state_callback(&event);
    assert(published == (state == QL_DATA_CALL_CONNECTED));
}

static void check_partial_operator_response(void) {
    CC_Deque *queue = NULL;
    void *candidate = NULL;
    char response[] = "+COPS: (1,\"Test\",\"T\",\"46001\",7),(1,\"Incomplete\"";
    assert(cc_deque_new(&queue) == CC_OK);
    assert(!parse_oper_list_info(queue, response));
    assert(cc_deque_size(queue) == 1);
    assert(cc_deque_get_at(queue, 0, &candidate) == CC_OK);
    assert(strcmp(candidate, "\"46001\"") == 0);
    cc_deque_destroy_cb(queue, free);
    puts("COPS partial response: parser returned false and retained one candidate");
}

int main(void) {
    seas_log_set_level(SEAS_LEVEL_INFO);
    at(100, 1);
    assert(dail_stop_data_call(1, "BOUNDARY"));
    callback("profile_mismatch", 2, QL_DATA_CALL_TYPE_IPV4, QL_DATA_CALL_DISCONNECTED);
    callback("family_mismatch", 1, QL_DATA_CALL_TYPE_IPV6, QL_DATA_CALL_DISCONNECTED);
    callback("connected_does_not_consume", 1, QL_DATA_CALL_TYPE_IPV4, QL_DATA_CALL_CONNECTED);

    at(130, 999999999L);
    callback("seconds_30", 1, QL_DATA_CALL_TYPE_IPV4, QL_DATA_CALL_DISCONNECTED);
    callback("consumed_once", 1, QL_DATA_CALL_TYPE_IPV4, QL_DATA_CALL_DISCONNECTED);

    at(200, 0);
    assert(dail_stop_data_call(1, "EXPIRES"));
    at(231, 0);
    callback("seconds_31", 1, QL_DATA_CALL_TYPE_IPV4, QL_DATA_CALL_DISCONNECTED);

    at(300, 0);
    next_stop_result = -1;
    assert(!dail_stop_data_call(1, "SDK_REJECTS_STOP"));
    next_stop_result = 0;
    callback("stop_error_clears", 1, QL_DATA_CALL_TYPE_IPV4, QL_DATA_CALL_DISCONNECTED);

    at(400, 0);
    assert(dail_stop_data_call(1, "BEFORE_NEW_START"));
    dial_mng_t manager = {.profile_idx = 1, .is_func_called = true};
    assert(dail_start_data_call(&manager) && !manager.is_func_called);
    callback("new_start_clears", 1, QL_DATA_CALL_TYPE_IPV4, QL_DATA_CALL_DISCONNECTED);

    at(500, 0);
    assert(dail_stop_data_call(1, "EARLIER"));
    at(501, 0);
    assert(dail_stop_data_call(1, "LATEST"));
    callback("one_slot", 1, QL_DATA_CALL_TYPE_IPV4, QL_DATA_CALL_DISCONNECTED);
    check_partial_operator_response();
    return 0;
}
