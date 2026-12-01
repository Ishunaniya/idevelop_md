#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
    printf 'Usage: bash %s <rtms_sdk-repo> <skes-repo>\n' "$0" >&2
    exit 2
fi

validation_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
scratch_dir=$(mktemp -d /tmp/modem-mng-host-contract.XXXXXX)
rtms_dir="$scratch_dir/rtms"
skes_dir="$scratch_dir/skes"
cjson_dir="$scratch_dir/cjson"
nanomsg_dir="$scratch_dir/nanomsg"
libev_dir="$scratch_dir/libev"
mkdir -p "$rtms_dir" "$skes_dir" "$cjson_dir" "$nanomsg_dir" "$libev_dir" \
    "$scratch_dir/include/nanomsg"

git -C "$1" archive 1eb5dd832b23bb399d236911f3cd9658b89894ff \
    apps/modem_mng 3rdparty/cjson/cJSON-1.7.15.tar.gz \
    3rdparty/nanomsg/nanomsg-1.2.tar.gz 3rdparty/libev/libev-4.33.tar.gz |
    tar -x -C "$rtms_dir"
git -C "$2" archive 73661c32b426d0c208a17a31f61a04559deb06c7 \
    skes-apps/skes-dataengine/core skes-apps/skes-dataengine/interfaces \
    skes-apps/skes-dataengine/third_party |
    tar -x -C "$skes_dir"

tar -xf "$rtms_dir/3rdparty/cjson/cJSON-1.7.15.tar.gz" --strip-components=1 -C "$cjson_dir"
tar -xf "$rtms_dir/3rdparty/nanomsg/nanomsg-1.2.tar.gz" --strip-components=1 -C "$nanomsg_dir"
tar -xf "$rtms_dir/3rdparty/libev/libev-4.33.tar.gz" --strip-components=1 -C "$libev_dir"

cmake -S "$nanomsg_dir" -B "$scratch_dir/nanomsg-build" \
    -DNN_TESTS=OFF -DNN_TOOLS=OFF -DNN_STATIC_LIB=ON > "$scratch_dir/nanomsg.log" 2>&1
cmake --build "$scratch_dir/nanomsg-build" --parallel 2 >> "$scratch_dir/nanomsg.log" 2>&1
for header in nn reqrep pubsub; do
    cp "$nanomsg_dir/src/$header.h" "$scratch_dir/include/nanomsg/"
done
gcc -c "$cjson_dir/cJSON.c" -o "$scratch_dir/cjson.o"

modem_dir="$rtms_dir/apps/modem_mng"
dataengine_dir="$skes_dir/skes-apps/skes-dataengine"
compile_flags=(-DUSE_IMX6U_DIAL -I "$scratch_dir/include" -I "$scratch_dir" \
    -I "$modem_dir" -I "$modem_dir/traffic_sql")
g++ -std=c++14 "${compile_flags[@]}" -c "$modem_dir/nanomsg_process.cpp" -o "$scratch_dir/modem_ipc.o"
g++ -std=c++17 -ffunction-sections -fdata-sections "${compile_flags[@]}" \
    -I "$dataengine_dir" -I "$dataengine_dir/third_party" -I "$libev_dir" \
    "$validation_dir/host_contract.cpp" "$scratch_dir/modem_ipc.o" "$scratch_dir/cjson.o" \
    "$scratch_dir/nanomsg-build/libnanomsg.a" -lsqlite3 -pthread \
    -Wl,--gc-sections,--wrap=system,--wrap=sqlite3_open,--wrap=fopen \
    -o "$scratch_dir/host_contract"

if ! timeout 25 "$scratch_dir/host_contract" "$scratch_dir/traffic.db" > "$scratch_dir/host_contract.log" 2>&1; then
    cat "$scratch_dir/host_contract.log" >&2
    exit 1
fi
rg -o 'PASS .*|^(SQL error|\[NetworkStatusQuery\] Parse error).*' "$scratch_dir/host_contract.log"
printf 'Log and fixtures: %s\n' "$scratch_dir"
