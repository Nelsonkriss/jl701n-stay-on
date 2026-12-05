"""Check the Bluetooth idle timer in the pinned JieLi JL701N SoundBox SDK."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


KIT = Path(__file__).resolve().parent
BT = "apps/soundbox/task_manager/bt/bt_event_fun.c"
KEYS = "apps/soundbox/task_manager/app_common.c"
BATTERY = "apps/soundbox/power_manage/app_power_manage.c"


def run(args, cwd=None):
    result = subprocess.run(
        args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if result.returncode:
        raise RuntimeError(result.stderr or result.stdout or f"Command failed: {args[0]}")
    return result.stdout


def make_flags(sdk, toolchain):
    lines = (sdk / "Makefile").read_text(encoding="utf-8-sig").splitlines()
    flags = []
    for variable in ("CFLAGS", "DEFINES", "INCLUDES"):
        start = next(i for i, line in enumerate(lines) if line.startswith(variable + " :="))
        for line in lines[start + 1:]:
            line = line.strip()
            if not line:
                break
            flags.extend(line.rstrip(chr(92)).split())
            if not line.endswith(chr(92)):
                break
    include = str(toolchain / "pi32v2-include")
    return [arg.replace("$(SYS_INC_DIR)", include) for arg in flags]


def c_function(source, name):
    match = re.search(r"^void " + name + r"\(void\)\s*\{.*?^\}", source, re.M | re.S)
    if not match:
        raise ValueError(f"C definition missing: {name}")
    return match.group(0)


def ir_function(ir, name):
    pattern = r"^define [^\n]*@" + name + r"\([^\n]*\)[^\n]*\{.*?^\}"
    match = re.search(pattern, ir, re.M | re.S)
    if not match:
        raise ValueError(f"Target IR definition missing: {name}")
    return match.group(0)


def compile_source(compiler, flags, sdk, source, *, ir=False):
    action = ["-S", "-emit-llvm", "-O0", "-g0"] if ir else ["-E", "-P"]
    return run([compiler, *flags, *action, source, "-o", "-"], cwd=sdk)


def require(expression, message):
    if not expression:
        raise ValueError(message)


def prepare_reference(source, root):
    sdk = root / "sdk"
    sdk.mkdir()
    shutil.copyfile(source / "Makefile", sdk / "Makefile")

    def omit_build_products(directory, names):
        return [name for name in names if not (Path(directory) / name).is_dir()
                and Path(name).suffix.lower() not in {".h", ".c", ".inc", ".def"}]

    for tree in ("apps", "cpu", "include_lib"):
        shutil.copytree(source / tree, sdk / tree, ignore=omit_build_products)

    for name in ("disable-bt-idle-shutdown.patch", "reference-test-fixture.patch"):
        patch = str(KIT / name)
        try:
            run(["git", "apply", "--no-index", "--check", patch], cwd=root)
        except RuntimeError:
            # An already-patched checkout must contain this exact change.
            run(["git", "apply", "--no-index", "--reverse", "--check", patch], cwd=root)
        else:
            run(["git", "apply", "--no-index", patch], cwd=root)
    return sdk


def test_variant(sdk, output, compiler, host, flags, disabled):
    output.mkdir()
    flags = [*flags, f"-DCONFIG_DISABLE_BT_IDLE_SHUTDOWN={disabled}"]
    macros = run([compiler, *flags, "-dM", "-E", BT], cwd=sdk)
    for name, value in (("TCFG_AUTO_SHUT_DOWN_TIME", 0 if disabled else 900),
                        ("TCFG_SYS_LVD_EN", 1)):
        require(re.search(rf"^#define {name}\s+{value}\s*$", macros, re.M),
                f"Unexpected {name} for switch {disabled}")
    source = compile_source(compiler, flags, sdk, BT)
    helpers = [c_function(source, "sys_auto_shut_down_" + action)
               for action in ("enable", "disable")]
    (output / "sdk_idle_timer.inc").write_text("\n\n".join(helpers) + "\n", encoding="ascii")

    bt_ir = compile_source(compiler, flags, sdk, BT, ir=True)
    enable = ir_function(bt_ir, "sys_auto_shut_down_enable")
    disable = ir_function(bt_ir, "sys_auto_shut_down_disable")
    registrations = [line for line in enable.splitlines() if "call " in line
                     and "@sys_timeout_add(" in line and "@sys_enter_soft_poweroff" in line]
    require(len(registrations) == (0 if disabled else 2), "Unexpected timer registrations")
    require(("@sys_timeout_del(" in disable) == (disabled == 0), "Unexpected timer cleanup")
    disconnect = ir_function(bt_ir, "bt_hci_event_disconnect")
    require("@get_total_connect_dev(" in disconnect and "@sys_auto_shut_down_enable(" in disconnect,
            "Bluetooth disconnect handler does not route to the tested timer")
    connect = ir_function(bt_ir, "bt_status_connect")
    require("@sys_auto_shut_down_disable(" in connect, "Missing Bluetooth connect dispatch")
    start_ir = compile_source(compiler, flags, sdk, "apps/soundbox/task_manager/bt/bt_switch_fun.c", ir=True)
    require("@sys_auto_shut_down_enable(" in ir_function(start_ir, "bt_task_start"),
            "Bluetooth startup does not route to the tested timer")

    exe = output / ("timer_test.exe" if os.name == "nt" else "timer_test")
    run([host, "-std=c99", f"-DEXPECT_DISABLED={disabled}", "-I", str(output),
         str(KIT / "timer_test.c"), "-o", str(exe)])
    print(run([str(exe)]), end="")

    functions = {}
    for unit, names in ((KEYS, ["app_common_key_msg_deal"]),
                        ("apps/soundbox/task_manager/power_off/power_off.c", ["power_off_deal"]),
                        (BATTERY, ["app_power_event_handler", "vbat_check"])):
        ir = compile_source(compiler, flags, sdk, unit, ir=True)
        for name in names:
            functions[name] = ir_function(ir, name)
    require("@power_off_deal(" in functions["app_common_key_msg_deal"], "Missing power-key dispatch")
    require("@sys_enter_soft_poweroff(" in functions["app_power_event_handler"]
            and "@soft_poweroff_mode(" in functions["app_power_event_handler"],
            "Missing low-battery shutdown path")
    return functions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, required=True, help="pinned SDK directory with Makefile")
    parser.add_argument("--toolchain", type=Path, required=True, help="JieLi Windows pi32 directory")
    parser.add_argument("--host-cc", type=Path, required=True, help="path to a native C99 compiler")
    args = parser.parse_args()
    toolchain = args.toolchain.resolve()
    compiler = toolchain / "bin" / ("clang.exe" if os.name == "nt" else "clang")
    host = args.host_cc.resolve()
    require(compiler.is_file() and host.is_file(), "Expected JieLi and native compilers at given paths")
    with tempfile.TemporaryDirectory(prefix="jl701n-idle-") as stage:
        root = Path(stage)
        sdk = prepare_reference(args.sdk.resolve(), root)
        flags = make_flags(sdk, toolchain)
        control = test_variant(sdk, root / "control", compiler, host, flags, 0)
        keep_on = test_variant(sdk, root / "keep_on", compiler, host, flags, 1)
        for name in control:
            require(control[name] == keep_on[name], f"Target compiler output changed for {name}")
        print("PASS  Bluetooth startup, connect and last-link disconnect route to the tested helpers")
        print("PASS  Two target soft-poweroff timer registrations in the control, zero with the change")
        print("PASS  Target compiler output matches for key dispatch, manual shutdown, battery checking")
        print("      and low-battery event handling. Low-voltage detection is enabled in both builds.")


if __name__ == "__main__":
    main()
