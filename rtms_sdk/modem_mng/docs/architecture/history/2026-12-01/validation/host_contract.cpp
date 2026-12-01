#include "nanomsg_process.hpp"
#include "nanomsg_json_frame.hpp"
#include "imx6ull/nw/network_configurator.hpp"
#include "imx6ull/state/platform_modem_state.hpp"
#include "core/network_status_query.cc"

#include <array>
#include <atomic>
#include <cerrno>
#include <cstring>
#include <iostream>
#include <memory>
#include <stdexcept>

static const char *test_db;
static const char *expected_db = "/usrdata/traffic_record.db";
static const char *const monthly = "MonthlyTraffic";
static const char *const history = "HistoryTraffic";
static const char *const prior = "2026-11-30 23:59:59";
static const char *const next = "2026-12-01 00:00:00";
static const char fixture_interface[] = "fixture0";
static std::atomic<bool> fixture_online{false};

extern "C" int __real_sqlite3_open(const char*, sqlite3**);
extern "C" int __wrap_sqlite3_open(const char* path, sqlite3** handle)
{
    if (std::strcmp(path, expected_db) != 0) return SQLITE_CANTOPEN;
    return __real_sqlite3_open(test_db, handle);
}
extern "C" int __wrap_system(const char* command)
{
    return std::strcmp(command, "mkdir -p /media/sdcard/traffic/") == 0 ? 0 : -1;
}
extern "C" FILE *__real_fopen(const char*, const char*);
extern "C" FILE *__wrap_fopen(const char* path, const char* mode)
{
    if (std::strcmp(path, "/tmp/sim_slot_status.json") == 0) {
        errno = ENOENT;
        return nullptr;
    }
    return __real_fopen(path, mode);
}
extern "C" void dial_log(const char*, ...) {}
std::string NanoReqHandler::netif_name;
ModemSnapshot PlatformModemState::snapshot()
{
    ModemSnapshot state;
    state.csq = 0;
    state.imei = "111111111111111";
    state.imsi = "222222222222222";
    state.iccid = "33333333333333333333";
    state.plmn = "00101";
    state.apn = "fixture-apn";
    state.network_registration = "registered roaming";
    const bool online = fixture_online.load();
    state.pdn_status = online ? 1 : 0;
    if (!online) state.dial_failure = "fixture link down";
    return state;
}
void PlatformModemState::refreshApn() {}
bool NetworkConfigurator::hasIpv4Address(const std::string& interface_name)
{
    return interface_name == fixture_interface && fixture_online.load();
}
bool NetworkConfigurator::hasDefaultRoute(const std::string& interface_name)
{
    return interface_name == fixture_interface && fixture_online.load();
}
bool NetworkConfigurator::canReachInternet(const std::string& interface_name, int)
{
    return interface_name == fixture_interface && fixture_online.load();
}

static void require(bool condition, const char* description)
{
    if (!condition) throw std::runtime_error(description);
    std::cout << "PASS " << description << '\n';
}

struct Socket
{
    int fd;
    explicit Socket(int protocol) : fd(nn_socket(AF_SP, protocol))
    {
        const int timeout_ms = 1200;
        if (fd < 0 ||
            nn_setsockopt(fd, NN_SOL_SOCKET, NN_RCVTIMEO,
                          &timeout_ms, sizeof(timeout_ms)) != 0 ||
            nn_setsockopt(fd, NN_SOL_SOCKET, NN_SNDTIMEO,
                          &timeout_ms, sizeof(timeout_ms)) != 0) {
            throw std::runtime_error("socket setup");
        }
    }
    ~Socket() { nn_close(fd); }
    void connect(const char* address)
    {
        if (nn_connect(fd, address) < 0) throw std::runtime_error("socket connect");
    }
    std::string receive()
    {
        char* data = nullptr;
        const int size = nn_recv(fd, &data, NN_MSG, 0);
        if (size <= 0) throw std::runtime_error("socket receive");
        std::string result(data, size);
        nn_freemsg(data);
        return result;
    }
};

using Json = std::unique_ptr<cJSON, decltype(&cJSON_Delete)>;
static Json parse(const std::string& frame)
{
    return Json(cJSON_ParseWithLength(frame.data(), frame.size()), cJSON_Delete);
}

static const cJSON* get(const cJSON* object, const char* key)
{
    return cJSON_GetObjectItemCaseSensitive(object, key);
}

static bool number(const cJSON* item, int expected)
{
    return cJSON_IsNumber(item) && item->valuedouble == expected;
}

static bool string(const cJSON* item, const char* expected)
{
    return cJSON_IsString(item) && std::strcmp(item->valuestring, expected) == 0;
}

struct StopServer {
    NanoReqHandler& handler;
    std::thread& worker;
    ~StopServer()
    {
        handler.set_isExit(true);
        worker.join();
    }
};

static void checkRep()
{
    const char* url = "inproc://modem-doc-recheck-rep";
    NanoReqHandler rep(url);
    require(rep.isValid(), "production REP binds");
    NanoReqHandler::netif_name = fixture_interface;
    std::thread worker([&rep] { rep.processModemRequests(); });
    StopServer stop{rep, worker};
    Socket req(NN_REQ);
    req.connect(url);
    std::string payload = R"({"ts":1700000000000,"status":{"network":["cellular"]}})";
    const auto query = [&] {
        if (nn_send(req.fd, payload.data(), payload.size(), 0) !=
            static_cast<int>(payload.size())) throw std::runtime_error("REQ send");
        return req.receive();
    };
    const auto first_reply = query();
    auto json = parse(first_reply);
    const auto* cellular = get(get(get(json.get(), "status"), "network"), "cellular");
    require(cJSON_IsObject(cellular) && first_reply.back() == '\0' &&
            first_reply.find('\0') == first_reply.size() - 1,
            "REQ without NUL, REP object with trailing NUL");
    const auto* ts = get(json.get(), "ts");
    const auto now = std::time(nullptr);
    require(cJSON_IsNumber(ts) && ts->valuedouble >= now - 15 &&
            ts->valuedouble <= now, "REP timestamp in wall-clock seconds");
    require(number(get(cellular, "csq"), 0) && number(get(cellular, "pdn_status"), 0) &&
            number(get(cellular, "network_online"), 0) && number(get(cellular, "roaming"), 1) &&
            string(get(cellular, "dial_failure"), "fixture link down"),
            "i.MX6ULL projection preserves zero CSQ and fixture state");
    require(string(get(cellular, "imei"), "111111111111111") &&
            string(get(cellular, "imsi"), "222222222222222") &&
            string(get(cellular, "iccid"), "33333333333333333333") &&
            string(get(cellular, "apn"), "fixture-apn") &&
            string(get(cellular, "lac"), "271a") &&
            string(get(cellular, "cellid"), "0d176547"), "fixture identity and LAC/cell ID defaults");
    fixture_online.store(true);
    const auto online_reply = query();
    const auto online_json = parse(online_reply);
    const auto* online_cellular = get(get(get(online_json.get(), "status"), "network"), "cellular");
    require(number(get(online_cellular, "network_online"), 1) &&
            number(get(online_cellular, "pdn_status"), 1) &&
            string(get(online_cellular, "register"), "registered roaming"),
            "production online REP reports network_online=1 with string register");
    const auto original = ParseModemResponse(online_reply);
    require(original.signal_strength == 0 && original.sim_present == -1 &&
            original.network_type == "2G" && !original.is_registered &&
            !original.is_network_online && !original.is_connected,
            "SKES retains partial fields and reports offline for production online response");
    auto modified = nlohmann::json::parse(online_reply.c_str());
    modified.at("status").at("network").at("cellular").at("register") = 5;
    const auto adapted = ParseModemResponse(modified.dump());
    require(adapted.signal_strength == original.signal_strength &&
            adapted.network_type == original.network_type && adapted.sim_present == original.sim_present &&
            adapted.is_registered && adapted.is_network_online && adapted.is_connected,
            "changing only register to integer 5 makes SKES report online");
    payload.append("\0 \0", 3);
    const auto padded = parse(query());
    require(cJSON_IsObject(get(get(get(padded.get(), "status"), "network"), "cellular")),
            "REP round trip accepts NUL-padded frame");
    payload = R"({"ts":1700000000000,"status":{"network":["wifi","cellular"]}})";
    const auto multi = parse(query());
    require(cJSON_IsObject(get(get(get(multi.get(), "status"), "network"), "cellular")),
            "non-cellular string preceding cellular keeps matching item");
}

static void checkPub()
{
    const char* url = "inproc://modem-doc-recheck-pub";
    auto& publisher = NetWork_EventPublisher::getInstance();
    require(publisher.init(url), "production PUB binds");
    Socket subscriber(NN_SUB);
    if (nn_setsockopt(subscriber.fd, NN_SUB, NN_SUB_SUBSCRIBE, "", 0) != 0)
        throw std::runtime_error("SUB subscribe");
    subscriber.connect(url);
    std::string frame;
    for (unsigned attempt = 0; attempt < 4 && frame.empty(); ++attempt) {
        if (!publisher.pub("fixture", "fixture description", 6))
            throw std::runtime_error("PUB send");
        try { frame = subscriber.receive(); } catch (const std::runtime_error&) {}
    }
    auto json = parse(frame);
    const auto* all = get(get(json.get(), "event"), "all");
    const auto* names = get(all, "names");
    const auto* record = cJSON_GetArrayItem(get(all, "data"), 0);
    const auto* timestamp = get(json.get(), "ts");
    require(!frame.empty() && frame.back() == '\0' &&
            cJSON_GetArraySize(names) == 3 && cJSON_GetArraySize(record) == 3 &&
            string(cJSON_GetArrayItem(names, 0), "ts") &&
            string(cJSON_GetArrayItem(names, 1), "event_code") &&
            string(cJSON_GetArrayItem(names, 2), "description"),
            "PUB observable payload terminator and field order");
    require(cJSON_IsNumber(timestamp) &&
            number(cJSON_GetArrayItem(record, 0), timestamp->valueint) &&
            number(cJSON_GetArrayItem(record, 1), 6) &&
            string(cJSON_GetArrayItem(record, 2), "fixture description") &&
            cJSON_GetArraySize(json.get()) == 2,
            "PUB carries repeated timestamp, event code and description");
}

static void checkSqlite()
{
    auto* db = TrafficDatabase::getInstance();
    const auto read = [db](const char* table) {
        return TrafficDatabase::getLastRecordFromDB(db->dbRef, table);
    };
    const auto update = [db](const char* table, int sent, int received, const char* time) {
        return db->updateOldestRecord(table, sent + received, sent, received, 4000, time);
    };
    require(db->ensureReady() && read(monthly).valid && read(history).valid &&
            read(monthly).totalValue == 0 && read(history).totalValue == 0,
            "SQLite initializes both traffic tables with valid zero records");
    require(db->beginTransaction() && update(monthly, 123, 456, prior) &&
            update(history, 1000, 2000, prior) && db->commitTransaction() &&
            read(monthly).sentValue == 123 && read(history).receivedValue == 2000,
            "SQLite commits both traffic records");
    const char* fault = "CREATE TRIGGER block_history BEFORE UPDATE ON HistoryTraffic "
                        "BEGIN SELECT RAISE(ABORT,'injected write failure'); END";
    if (sqlite3_exec(db->dbRef, fault, nullptr, nullptr, nullptr) != SQLITE_OK) throw std::runtime_error("SQLite setup trigger");
    require(db->beginTransaction() && update(monthly, 1, 2, next) && !update(history, 1001, 2002, next),
            "SQLite injects failure after first table update");
    db->rollbackTransaction();
    require(read(monthly).recordTime == prior && read(monthly).receivedValue == 456 &&
            read(history).recordTime == prior && read(history).sentValue == 1000,
            "SQLite rollback retains both earlier records");
    if (sqlite3_exec(db->dbRef, "DROP TRIGGER block_history", nullptr, nullptr, nullptr) != SQLITE_OK) throw std::runtime_error("SQLite drop trigger");
    require(db->beginTransaction() && update(monthly, 1, 2, next) &&
            update(history, 1001, 2002, next) && db->commitTransaction() &&
            read(monthly).recordTime == next && read(history).recordTime == next,
            "SQLite retry commits both records");
    db->insert(monthly, 9, 4, 5, 0, "2026-12-99 00:00:00");
    require(!read(monthly).valid && read(history).valid,
            "SQLite reader rejects latest invalid calendar date");
}

static void checkFrameAndAccounting()
{
    const std::string json = R"({"ts":1700000000000,"status":{"network":["cellular"]}})";
    struct Frame {
        const char* label;
        std::string value;
        bool allow_legacy;
        bool accepted;
    };
    const std::array<Frame, 9> cases{{
        {"JSON without NUL", json, false, true},
        {"JSON with NUL and whitespace padding", json + std::string("\0 \0", 3), false, true},
        {"truncated JSON", json.substr(0, json.size() - 1), false, false},
        {"legacy suffix enabled", json + " --raw", true, true},
        {"legacy suffix disabled", json + " --raw", false, false},
        {"legacy suffix without separator", json + "--raw", true, false},
        {"legacy suffix after NUL", json + std::string(" \0--raw", 7), true, false},
        {"legacy suffix after non-object", "[] --raw", true, false},
        {"other suffix", json + " --report", true, false},
    }};
    for (const auto& frame : cases) {
        cJSON* object = modemParseJsonFrame(frame.value.data(), frame.value.size(), frame.allow_legacy);
        const bool accepted = object != nullptr;
        cJSON_Delete(object);
        require(accepted == frame.accepted, frame.label);
    }

    ModemTraffic::Accounting counters;
    counters.observe(6000000000ULL, 5000000000ULL, 9, "2026-11");
    require(counters.month_rx == 0 && counters.history_rx == 0, "first sample sets baseline");
    counters.observe(6000000010ULL, 5000000020ULL, 9, "2026-11");
    require(counters.month_rx == 10 && counters.month_tx == 20, "64-bit delta");
    counters.observe(4, 6, 9, "2026-11");
    require(counters.month_rx == 14 && counters.month_tx == 26, "counter reset");
    counters.observe(3, 7, 10, "2026-11");
    require(counters.month_rx == 17 && counters.month_tx == 33, "interface replaced");
    counters.observe(5, 10, 10, "2026-12");
    require(counters.month_rx == 2 && counters.month_tx == 3 &&
            counters.history_rx == 19 && counters.history_tx == 36, "month rollover");
}

int main(int argc, char** argv)
{
    if (argc != 2) return 2;
    test_db = argv[1];
    try {
        checkFrameAndAccounting();
        checkRep();
        checkPub();
        checkSqlite();
    } catch (const std::exception& error) {
        std::cerr << "FAIL " << error.what() << '\n';
        return 1;
    }
}
