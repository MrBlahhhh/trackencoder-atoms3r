"""Compile real CAN/IMU translation units with fake external hardware APIs."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

here = Path(__file__).resolve().parent
repo = here.parent.parent
compiler = os.environ.get("CXX") or shutil.which("g++")
if not compiler:
    bundled = Path.home() / ".platformio/packages/toolchain-gccmingw32/bin/g++.exe"
    if bundled.exists():
        compiler = str(bundled)
if not compiler:
    raise SystemExit("Set CXX to a C++17 compiler or put g++ on PATH")
with tempfile.TemporaryDirectory(prefix="atoms3r-host-") as output:
    for name in ("can_regression", "imu_regression", "gps_regression"):
        executable = Path(output) / (name + (".exe" if os.name == "nt" else ""))
        command = [compiler, "-std=c++17"]
        if os.name == "nt":
            command += ["-mno-ms-bitfields", "-static"]
        command += ["-I" + str(here / "stubs"), "-I" + str(repo / "include"),
                    "-I" + str(repo / "lib/vtp1"), str(here / (name + ".cpp")),
                    str(repo / "lib/vtp1/vtp1_encode.c"), "-o", str(executable)]
        subprocess.run(command, check=True)
        subprocess.run([str(executable)], check=True)
