#!/usr/bin/env python3
"""只读核验 OTA 头、tar 成员和 file.info；仅输出元数据，不输出配置正文。"""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile


def inspect_package(path, root):
    raw = path.read_bytes()
    if raw[:4] != bytes.fromhex("55aa55aa"):
        raise ValueError("unexpected OTA magic")
    if len(raw) < 32 or int.from_bytes(raw[6:10], "big") != len(raw) - 32:
        raise ValueError("unexpected OTA payload size")
    if raw[10:12] != b"\0\0":
        raise ValueError("signed/encrypted payload is outside this script's scope")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(raw[32:]))) as archive:
        for member in archive.getmembers():
            if member.isfile():
                key = member.name.removeprefix("./")
                if key in files:
                    raise ValueError("duplicate tar member")
                # Read in memory only; never extract or execute archive members.
                files[key] = archive.extractfile(member).read()
    manifest = json.loads(files["file.info"])
    rows = []
    referenced = set()
    for item in manifest["update_list"]:
        key = item["path"].lstrip("/")
        payload = files[key]
        actual = hashlib.md5(payload).hexdigest()
        declared = item["md5"]
        # Legacy manifests omit leading hexadecimal zeroes.
        matched = int(actual, 16) == int(declared, 16)
        rows.append({"path": key, "md5_declared": declared,
                     "md5_actual": actual, "matched": matched})
        referenced.add(key)
    members = []
    for key, payload in sorted(files.items()):
        members.append({"path": key, "size": len(payload),
                        "sha256": hashlib.sha256(payload).hexdigest(),
                        "is_elf": payload.startswith(b"\x7fELF")})
    return {"package": str(path.relative_to(root)), "size": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(), "members": members,
            "manifest": rows,
            "unlisted_files": sorted(set(files) - referenced - {"file.info"}),
            "manifest_matches": all(row["matched"] for row in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", default="/mnt/hgfs/Chongqing_Dima")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = Path(args.root)
    packages = [inspect_package(path, root) for path in sorted(root.rglob("*.img"))]
    result = {"package_count": len(packages),
              "all_manifests_match": all(p["manifest_matches"] for p in packages),
              "packages": packages}
    encoded = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(encoded, encoding="utf-8")
        print(json.dumps({"package_count": len(packages),
                          "all_manifests_match": result["all_manifests_match"],
                          "output": str(args.output)}, ensure_ascii=False))
    else:
        print(encoded, end="")
    return 0 if result["all_manifests_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
