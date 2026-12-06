"""下载第三方许可全文到 `licenses/`（一次性维护脚本，需要联网）。

之所以用脚本而不是手抄：许可文本必须逐字准确，抄错一个字就失去法律效力。
脚本只在更新依赖时跑一次；平时仓库里已经带着生成好的文本。

用法：
    .\\runtime\\python\\python.exe scripts\\fetch_licenses.py
"""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "licenses"

BASE = "https://raw.githubusercontent.com/spdx/license-list-data/main/text/"
# 文件名 -> SPDX 文本文件名
LICENSES = {
    "LGPL-3.0-or-later.txt": "LGPL-3.0-or-later.txt",   # 已包含 GPL-3.0 全文
    "LGPL-2.1-or-later.txt": "LGPL-2.1-or-later.txt",
    "Apache-2.0.txt": "Apache-2.0.txt",
    "PSF-2.0.txt": "PSF-2.0.txt",
    "OFL-1.1.txt": "OFL-1.1.txt",
    "ISC.txt": "ISC.txt",
    "MPL-2.0.txt": "MPL-2.0.txt",
}


def main() -> int:
    TARGET.mkdir(parents=True, exist_ok=True)
    failed = 0
    for filename, spdx in LICENSES.items():
        url = BASE + spdx
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                data = response.read().decode("utf-8")
        except Exception as exc:                 # 网络不可用时保留已有文件
            print(f"  [skip] {filename}: {type(exc).__name__} {exc}")
            failed += 1
            continue
        if not data.strip():
            print(f"  [skip] {filename}: 空响应")
            failed += 1
            continue
        (TARGET / filename).write_text(data, encoding="utf-8", newline="\n")
        print(f"  [ok]   {filename}  {len(data) / 1024:.1f} KB")
    print(f"完成：{len(LICENSES) - failed}/{len(LICENSES)} 个文件在 {TARGET}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
