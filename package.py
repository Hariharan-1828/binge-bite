"""Builds the Lambda folder on any computer:  python package.py"""
import pathlib
import shutil
import subprocess
import sys

root = pathlib.Path(__file__).parent
build = root / "build"
shutil.rmtree(build, ignore_errors=True)
shutil.copytree(root / "src", build, ignore=shutil.ignore_patterns("__pycache__"))
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "--no-warn-conflicts", "-r", str(root / "requirements.txt"), "--target", str(build),
                       "--python-version", "3.13", "--implementation", "cp", "--only-binary=:all:",
                       "--platform", "manylinux2014_x86_64", "--platform", "manylinux_2_28_x86_64"])
for junk in list(build.rglob("__pycache__")):
    shutil.rmtree(junk, ignore_errors=True)
print("Ready. Size: %d MB. Next: sam deploy --guided" % (sum(f.stat().st_size for f in build.rglob("*") if f.is_file()) // 1_000_000))
