#!/usr/bin/env python3
"""Build, test, run, and install GnuChanSound without make rules."""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROGRAM = "GnuChanSound"
SOURCES = [ROOT / "src" / "main.c", ROOT / "src" / "gnuchan_lang.c"]
DESKTOP = ROOT / "gnuchansound.desktop"
DEFAULT_OUTPUT = Path("build") / PROGRAM


def run(command: list[str], *, env: dict[str, str] | None = None,
        check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(command, cwd=ROOT, env=env, check=False)
    if check and result.returncode != 0:
        raise SystemExit(result.returncode)
    return result


def build(output: Path) -> Path:
    compiler = os.environ.get("CC", "cc")
    pkg_config = os.environ.get("PKG_CONFIG", "pkg-config")
    if shutil.which(compiler) is None:
        raise SystemExit(f"error: C compiler not found: {compiler}")
    if shutil.which(pkg_config) is None:
        raise SystemExit("error: pkg-config is required")

    packages = ["x11", "xft"]
    probe = subprocess.run([pkg_config, "--exists", *packages], check=False)
    if probe.returncode != 0:
        raise SystemExit("error: install libx11-dev, libxft-dev, and pkg-config")
    flags = subprocess.run(
        [pkg_config, "--cflags", "--libs", *packages],
        check=False, capture_output=True, text=True,
    )
    if flags.returncode != 0:
        raise SystemExit("error: could not read X11/Xft compiler flags")

    output = output if output.is_absolute() else ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    version = (ROOT / "version.txt").read_text(encoding="utf-8").strip()
    command = [
        compiler, "-std=c11", "-Wall", "-Wextra", "-Wpedantic",
        *shlex.split(os.environ.get("CFLAGS", "-O2 -g")),
        f'-DGNUCHAN_SOUND_VERSION="{version}"',
        *[str(s) for s in SOURCES],
        "-o", str(output),
        *shlex.split(flags.stdout), "-lm",
    ]
    print("==> Building GnuChanSound", flush=True)
    run(command)
    output.chmod(0o755)
    print(f"Built {output}", flush=True)
    return output


def staged_path(destdir: Path, prefix: Path, relative: Path) -> Path:
    prefix = prefix.absolute()
    root = destdir / prefix.relative_to(prefix.anchor) if destdir != Path() else prefix
    return root / relative


def desktop_entry(binary: Path) -> str:
    lines = DESKTOP.read_text(encoding="utf-8").splitlines()
    executable = str(binary).replace("\\", "\\\\").replace('"', '\\"')
    executable = executable.replace("%", "%%")
    return "\n".join(
        f'Exec="{executable}"' if line.startswith("Exec=") else line
        for line in lines
    ) + "\n"


def install_files(binary: Path, prefix: Path, destdir: Path) -> tuple[Path, Path]:
    binary = binary.resolve()
    binary_target = staged_path(destdir, prefix, Path("bin") / PROGRAM)
    desktop_target = staged_path(
        destdir, prefix, Path("share") / "applications" / DESKTOP.name
    )
    binary_target.parent.mkdir(parents=True, exist_ok=True)
    desktop_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(binary, binary_target)
    binary_target.chmod(0o755)
    temporary = desktop_target.with_name(desktop_target.name + ".new")
    temporary.write_text(desktop_entry(binary_target), encoding="utf-8")
    temporary.chmod(0o644)
    os.replace(temporary, desktop_target)
    print(f"Installed {binary_target}", flush=True)
    print(f"Desktop entry: {desktop_target}", flush=True)
    return binary_target, desktop_target


def uninstall_files(prefix: Path, destdir: Path) -> None:
    targets = (
        staged_path(destdir, prefix, Path("bin") / PROGRAM),
        staged_path(destdir, prefix,
                    Path("share") / "applications" / DESKTOP.name),
    )
    for target in targets:
        try:
            target.unlink()
            print(f"Removed {target}", flush=True)
        except FileNotFoundError:
            pass


def within_home(path: Path) -> bool:
    try:
        path.resolve().relative_to(Path.home().resolve())
        return True
    except ValueError:
        return False


def elevate_if_needed(action: str, prefix: Path, destdir: Path,
                      output: Path) -> None:
    prefix = prefix.absolute()
    if destdir != Path() or os.geteuid() == 0 or within_home(prefix):
        return
    sudo = shutil.which("sudo")
    if not sudo:
        raise SystemExit(f"error: installing to {prefix} needs root; use sudo")
    os.execvp(sudo, [sudo, "env", f"PREFIX={prefix}",
                     f"DESTDIR={destdir}", f"OUTPUT={output}",
                     sys.executable, str(Path(__file__).resolve()), action])


def test_install(binary: Path) -> None:
    build_dir = ROOT / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="install-smoke-", dir=build_dir) as temp:
        stage = Path(temp)
        prefix = Path("/usr")
        binary_target, desktop_target = install_files(binary, prefix, stage)
        if not binary_target.is_file() or not os.access(binary_target, os.X_OK):
            raise SystemExit("error: staged binary is missing or not executable")
        if not desktop_target.is_file():
            raise SystemExit("error: staged desktop entry is missing")
        uninstall_files(prefix, stage)
        if binary_target.exists() or desktop_target.exists():
            raise SystemExit("error: staged uninstall left installed files")
    print("Staged install/uninstall test passed", flush=True)


def check(output: Path) -> None:
    binary = build(output)
    run([str(binary), "--version"])
    run([str(binary), "--self-test"])
    env = dict(os.environ)
    env["BIN"] = str(binary)
    run(["sh", "tests/smoke.sh"], env=env)
    test_install(binary)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        description="Build and manage GnuChanSound without GNU Make."
    )
    result.add_argument(
        "action", nargs="?",
        choices=("build", "run", "check", "install", "uninstall",
                 "test-install", "clean"),
        default="build",
    )
    result.add_argument("--prefix", type=Path,
                        default=Path(os.environ.get("PREFIX", "/usr/local")))
    result.add_argument("--destdir", type=Path,
                        default=Path(os.environ.get("DESTDIR", "")))
    result.add_argument("--output", type=Path,
                        default=Path(os.environ.get("OUTPUT", DEFAULT_OUTPUT)))
    return result


def main() -> int:
    args = parser().parse_args()
    if args.action == "clean":
        shutil.rmtree(ROOT / "build", ignore_errors=True)
        print("Removed build output", flush=True)
        return 0
    if args.action == "build":
        build(args.output)
    elif args.action == "run":
        run([str(build(args.output))])
    elif args.action == "check":
        check(args.output)
    elif args.action == "test-install":
        test_install(build(args.output))
    elif args.action == "install":
        elevate_if_needed(args.action, args.prefix, args.destdir, args.output)
        install_files(build(args.output), args.prefix, args.destdir)
    elif args.action == "uninstall":
        elevate_if_needed(args.action, args.prefix, args.destdir, args.output)
        uninstall_files(args.prefix, args.destdir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
