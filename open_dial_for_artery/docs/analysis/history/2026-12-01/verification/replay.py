#!/usr/bin/env python3
"""Reproduce the e4930fd source-analysis observations in a temporary directory."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import io
import os
from pathlib import Path
import re
import resource
import runpy
import shlex
import shutil
import signal
import subprocess
import tarfile
import tempfile


HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[4]
FIRMWARE_REV = "e4930fd3286bc5c6b5777ebd90b90757939cadd7"
LOG_READER_REV = "e4a5c722fbea0546cd13126693d6abec2a7a67e7"

SCENARIOS = (
    ("artery_all_normal", 600, 60, {"SIM_CEREG": "1", "SIM_CSQ": "22"}),
    ("artery_reg_down", 1500, 150, {"SIM_CEREG": "0", "SIM_CREG": "0", "SIM_CSQ": "15"}),
    ("artery_weak_signal", 900, 100, {"SIM_CEREG": "1", "SIM_CSQ": "3"}),
    ("artery_reg_timeout", 2400, 150, {"SIM_CEREG": "0", "SIM_CSQ": "18"}),
    ("artery_qeng_uninitialized", 420, 20, {"SIM_QENG_SINR": "210"}),
    ("artery_qeng_invalid_lte", 420, 20, {"SIM_HEARTBEAT_MCM_READY": "1", "SIM_LTE_VALID": "0"}),
    ("artery_qeng_mcm_failed", 420, 20, {"SIM_HEARTBEAT_MCM_READY": "1", "SIM_MCM_QUERY_RET": "1"}),
    ("artery_roamlink_mcm_valid", 420, 20, {"SIM_HEARTBEAT_MCM_READY": "1"}),
    ("artery_qeng_error", 120, 20, {"SIM_QENG_ERROR": "1"}),
    ("artery_qeng_timeout", 120, 20, {"SIM_QENG_DROP": "1"}),
)


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def archive(repo: Path, destination: Path, revision: str, *paths: str) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    data = git(repo, "archive", revision, *paths)
    with tarfile.open(fileobj=io.BytesIO(data)) as snapshot:
        snapshot.extractall(destination, filter="data")


def replay_redial(root: Path, firmware: Path) -> None:
    checks = runpy.run_path(str(WORKSPACE / "tests/redial_regression.py"))
    source = git(firmware, "show", f"{FIRMWARE_REV}:src/dial/dial.c").decode()
    prefix = checks["STUBS"]
    for signature in ("struct timespec diff(", "bool dail_start_data_call(", "bool dail_stop_data_call("):
        prefix += "\n" + checks["function"](source, signature) + "\n"
    connected = checks["handler"](source, "dial_stat_net_connected", "dial_stat_list_oper")
    start = checks["handler"](source, "dial_stat_start_call", "dial_stat_wait_for_connect")
    prefix += """
static void run_connected(dial_mng_t *p_dial_mng, struct timespec cur_timer) {
    struct timespec dif_timer;
    switch(p_dial_mng->dial_st) {
""" + connected + "default: break; }\n}\n"
    prefix += """
static void run_start(dial_mng_t *p_dial_mng, struct timespec cur_timer) {
    switch(p_dial_mng->dial_st) {
""" + start + "default: break; }\n}\n"
    helpers, body = checks["CHECKS"].split("int main(void) {", 1)
    assertion = "assert(m->dial_st==dial_stat_reg_check && m->is_func_called);"
    assert helpers.count(assertion) == 1
    observation = (
        'fprintf(stderr, "reg_check=%d gate=%d stop_calls=%d service_starts=%d\\n", '
        'm->dial_st==dial_stat_reg_check, m->is_func_called, stop_calls, service_starts);'
    )
    prefix += helpers.replace(assertion, observation + "\n    " + assertion, 1)
    body = body.replace("const struct timespec now={1061,0};", "", 1)
    body = body.replace("dial_mng_t m=initial_connection();", "m=initial_connection();", 1)
    groups = re.findall(r'(.*?)\s*puts\("PASS: ([^"\n]+)"\);', body, re.S)
    assert len(groups) == 11

    cases = [(str(i), code, name) for i, (code, name) in enumerate(groups, 1)]
    for policy in (1, 2):
        code, name = groups[8]
        code, changes = re.subn(
            r"policy=NET_POLICY_PREFER_ROAMLINK;\s*policy<=NET_POLICY_PREFER_SIM",
            f"policy={policy}; policy<={policy}",
            code,
        )
        assert changes == 1
        cases.append((f"9-policy-{policy}", code, name))

    folder = root / "redial"
    folder.mkdir()
    compiler = shlex.split(os.environ.get("CC", "cc"))
    failures = {}
    for label, code, name in cases:
        case = folder / f"{label}.c"
        executable = case.with_suffix("")
        case.write_text(
            prefix + "int main(void) {\nconst struct timespec now={1061,0};\n"
            "(void)now;\ndial_mng_t m;\n" + code + "\nreturn 0;\n}\n"
        )
        subprocess.run(
            compiler + ["-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
                        "-O2", str(case), "-o", str(executable)],
            check=True,
        )
        result = subprocess.run([str(executable)], text=True, capture_output=True)
        case.with_suffix(".log").write_text(result.stdout + result.stderr)
        first_line = result.stderr.splitlines()[0] if result.stderr else ""
        print(f"redial {label}: {result.returncode} {name} {first_line}".rstrip(), flush=True)
        if result.returncode:
            assert result.returncode == -signal.SIGABRT, result
            failures[label] = first_line
    assert set(failures) == {"2", "3", "9", "9-policy-1", "9-policy-2"}, failures
    assert set(failures.values()) == {"reg_check=1 gate=0 stop_calls=0 service_starts=0"}, failures
    print("redial: reproduced 8 passes and 3 failures in 11 top-level cases", flush=True)


def run_logged(command: list[str], log: Path, **kwargs) -> None:
    with log.open("wb") as output:
        subprocess.run(command, stdout=output, stderr=subprocess.STDOUT, check=True, **kwargs)


def build_host(root: Path, firmware: Path, reader: Path) -> Path:
    snapshot = root / "firmware"
    archive(firmware, snapshot, FIRMWARE_REV, "main.c", "src")
    archive(
        reader, root, LOG_READER_REV, "sim/hostrun_artery",
        "sim/hostrun_eg25/Makefile", "sim/hostrun_eg25/fakemodem.c",
        "sim/hostrun/Makefile", "sim/hostrun/fastclock.c",
    )
    sim = root / "sim/hostrun_artery"
    makefile = sim / "Makefile"
    makefile.write_text(
        makefile.read_text().replace("/home/tronlong/lyp/code/open_dial_for_artery", str(snapshot))
    )
    run_logged(["make", "-C", str(sim), "-j4"], root / "host-build.log")
    run_logged(["make", "-C", str(root / "sim/hostrun_eg25"), "fakemodem.so"], root / "pty-build.log")
    run_logged(["make", "-C", str(root / "sim/hostrun"), "fastclock.so"], root / "clock-build.log")
    subprocess.run(["cc", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror",
                    str(HERE / "host_paths.c"), "-o", str(root / "host_paths.so"), "-ldl"], check=True)
    return sim


def check_confirmed_functions(sim: Path) -> None:
    chapter = (HERE.parent / "10_源码函数索引.md").read_text()
    counts = [0, 0]
    inactive = {
        "src/json/cJSON.c": {"internal_malloc", "internal_realloc", "internal_free"},
        "src/opt_iniparser/dictionary.c": {"main"},
    }
    for path, table in re.findall(r"^### \x60([^\x60]+)\x60（\d+ 个）\n(.*?)(?=^#|\Z)", chapter, re.M | re.S):
        expected = set(re.findall(r"^\| \x60([^\x60]+)\x60 \| \d+ \| \d+ \|$", table, re.M))
        counts[0] += len(expected)
        expected -= inactive.get(path, set())
        obj = "artery_main.o" if path == "main.c" else Path(path).with_suffix(".o").name
        rows = subprocess.check_output(["nm", "--defined-only", str(sim / obj)], text=True)
        actual = {row[2] for line in rows.splitlines() if len(row := line.split()) == 3 and row[1] in {"t", "T"}}
        if path == "main.c":
            actual.remove("artery_product_main")
            actual.add("main")
        assert actual == expected, (path, actual - expected, expected - actual)
        counts[1] += len(actual)
    assert counts == [308, 304], counts
    print("function index: 308 indexed definitions, 304 host object symbols", flush=True)


def run_host_case(root: Path, driver: Path, name: str, seconds: int, factor: int, params: dict[str, str]) -> Path:
    fs = root / "cases" / name
    (fs / "tmp").mkdir(parents=True)
    (fs / "usr/dial").mkdir(parents=True)
    preload = ":".join(str(root / file) for file in (
        "host_paths.so", "sim/hostrun_eg25/fakemodem.so", "sim/hostrun/fastclock.so",
    ))
    env = {key: value for key, value in os.environ.items() if not key.startswith("SIM_")}
    env.update(ARTERY_AUDIT_ROOT=str(fs), ARTERY_AUDIT_TCP_OK="1",
               LD_PRELOAD=preload, SIM_TIME_SCALE=str(factor), **params)
    log = root / "logs" / f"{name}.log"
    with log.open("wb") as output, log.with_suffix(".stderr").open("wb") as error:
        subprocess.run([str(driver), str(seconds)], env=env, stdout=output, stderr=error, timeout=60, check=True)
    assert (fs / "tmp/dial_version").read_text().strip() == "dial_eg25_1.29.18", name
    print(f"host: {name} captured", flush=True)
    return log


def run_connected(root: Path, sim: Path) -> None:
    connected = root / "connected"
    shutil.copytree(sim, connected)
    stub = connected / "sdk_stubs.c"
    original = "                          ql_data_call_error_e* err) {\n    return 0;\n}"
    replacement = (
        "                          ql_data_call_error_e* err) {\n"
        "    memset(info, 0, sizeof(*info));\n"
        "    info->v4.state = QL_DATA_CALL_CONNECTED;\n"
        '    inet_pton(AF_INET, "127.0.0.1", &info->v4.addr.ip);\n    return 0;\n}'
    )
    text = stub.read_text()
    assert text.count(original) == 1
    stub.write_text("#include <arpa/inet.h>\n" + text.replace(original, replacement))
    run_logged(["make", "-C", str(connected), "-B"], root / "connected-build.log")
    log = run_host_case(root, connected / "driver", "connected", 160, 20, {"SIM_CEREG": "1", "SIM_CSQ": "22"})
    assert "wait_for_connect -> net_connected" in log.read_text(errors="replace")
    status = set((root / "cases/connected/tmp/dial_status").read_text().splitlines())
    assert {"state=net_connected", "channel=SIM", "status=1", "type=1", "ip=127.0.0.1"} <= status


def check_sim_state_transitions(root: Path) -> None:
    for name in ("all_normal", "weak_signal"):
        log = (root / "logs" / f"artery_{name}.log").read_text(errors="replace")
        assert "state: start_call -> wait_for_connect" in log, name
        assert "state: wait_for_connect -> reg_check" in log and "reason=START_CALL_TIMEOUT" in log, name
    for name in ("reg_down", "reg_timeout"):
        log = (root / "logs" / f"artery_{name}.log").read_text(errors="replace")
        assert all(marker in log for marker in (
            "reg_check timeout (300s)",
            "reg timeout: AT+COPS=0 unlock OK",
            "state: reg_check -> stop_cfun",
            "state: stop_cfun -> start_cfun",
            "state: start_cfun -> sim_init",
        )), name


def run_transport_and_callback(root: Path, sim: Path) -> None:
    at = root / "at_transport_audit"
    subprocess.run(
        ["cc", "-Wall", "-Wextra", "-Werror", str(HERE / "at_transport_audit.c"),
         str(sim / "at.o"), str(sim / "seas_log.o"), "-pthread", "-lutil", "-o", str(at)],
        check=True,
    )
    run_logged([str(at)], root / "at_transport_audit.log")
    print("AT transport: 6 assertions groups passed", flush=True)

    shutil.copyfile(HERE / "callback_audit.c", sim / "callback_audit.c")
    run_logged(["make", "-C", str(sim), "callback_audit.o"], root / "callback-build.log")
    callback = root / "callback_audit"
    objects = sorted(str(p) for p in sim.glob("*.o") if p.name != "driver.o")
    subprocess.run(
        ["cc", "-o", str(callback), *objects,
         "-Wl,--wrap=clock_gettime,--wrap=QL_Data_Call_Stop,--wrap=nw_mark_network_status", "-pthread", "-lm"],
        check=True,
    )
    logfile = root / "callback_audit.log"
    run_logged([str(callback)], logfile)
    output = logfile.read_text()
    actual = {}
    for label, body in re.findall(r"ASSERT_EVENT (\w+)\n(.*?)(?=ASSERT_EVENT|\Z)", output, re.S):
        attribution = re.search(r"DataCall disconnected \| initiator=(\S+) reason=(\S+)", body)
        actual[label] = attribution.groups() if attribution else "CONNECTED" if "Net Connected" in body else None
    unknown = ("SDK_URC", "UNSOLICITED")
    assert actual == {
        "profile_mismatch": unknown, "family_mismatch": unknown, "connected_does_not_consume": "CONNECTED",
        "seconds_30": ("APP_STOP", "BOUNDARY"), "consumed_once": unknown, "seconds_31": unknown,
        "stop_error_clears": unknown, "new_start_clears": unknown, "one_slot": ("APP_STOP", "LATEST"),
    }, actual
    assert "COPS partial response: parser returned false and retained one candidate" in output
    print("DataCall callbacks: 9 attribution observations matched", flush=True)
    print("Operator list: partial response retained one candidate", flush=True)


def replay_consumer(root: Path, reader: Path) -> None:
    assert git(reader, "rev-parse", "HEAD").decode().strip() == LOG_READER_REV, "idialLog HEAD mismatch"
    subprocess.run(["git", "-C", str(reader), "diff", "--quiet", LOG_READER_REV, "--", "."], check=True)
    build = root / "consumer-build"
    run_logged(
        ["make", "-C", str(reader), f"BUILD_ROOT={build}", "-j4", "hostruntest", "arterytest"],
        root / "consumer-build.log",
    )
    replay = root / "replay"
    for name in git(reader, "ls-tree", "-r", "--name-only", LOG_READER_REV, "--", "samples").decode().splitlines():
        file = Path(name)
        target = replay / file
        target.parent.mkdir(parents=True, exist_ok=True)
        fresh = root / "logs" / file.name
        target.symlink_to(fresh if file.parent.name == "hostrun_artery" and fresh.exists() else reader / file)
    test_dir = build / "tests/regression"
    run_logged([str(test_dir / "arterytest")], root / "arterytest.log", cwd=reader)
    assert "arterytest：37项，失败0" in (root / "arterytest.log").read_text()
    run_logged([str(test_dir / "hostruntest")], root / "hostruntest-original.log", cwd=reader)
    run_logged([str(test_dir / "hostruntest")], root / "hostruntest-fresh.log", cwd=replay)
    original = (root / "hostruntest-original.log").read_text()
    fresh = (root / "hostruntest-fresh.log").read_text()
    for output in (original, fresh):
        assert "20 结论例 + 11 新字段例:0 失败,0 跳过" in output
        assert len(re.findall(r"新心跳 samples/sim/hostrun_artery/.*✓", output)) == 6
    print("idialLog: original and freshly generated Artery fixtures passed replay", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--firmware", type=Path, default=Path("/home/tronlong/lyp/code/open_dial_for_artery"))
    parser.add_argument("--idiallog", type=Path, default=Path("/home/tronlong/lyp/perCode/idialLog"))
    parser.add_argument("--recovery-only", action="store_true", help="run the 11 recovery cases without the SDK or idialLog")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, resource.getrlimit(resource.RLIMIT_CORE)[1]))
    root = Path(tempfile.mkdtemp(prefix="artery-analysis-replay.")).resolve()
    print(f"Verification output: {root}", flush=True)
    replay_redial(root, args.firmware.resolve())
    if args.recovery_only:
        return
    reader = args.idiallog.resolve()
    sim = build_host(root, args.firmware.resolve(), reader)
    check_confirmed_functions(sim)
    (root / "logs").mkdir()
    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = []
        for index, (name, seconds, factor, params) in enumerate(SCENARIOS):
            if index >= 4:
                params = {"SIM_HEARTBEAT_ROAMLINK": "1", **params}
            futures.append(executor.submit(run_host_case, root, sim / "driver", name, seconds, factor, params))
        for future in futures:
            future.result()
    check_sim_state_transitions(root)
    run_connected(root, sim)
    run_transport_and_callback(root, sim)
    replay_consumer(root, reader)


if __name__ == "__main__":
    main()
