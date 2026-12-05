# Keeping a JL701N speaker on after Bluetooth disconnects

This kit disables the disconnected-idle shutdown timer in JieLi's SoundBox reference firmware. It includes the source change, an offline build target, and tests. The two reference-board builds linked successfully. This kit targets JieLi's demo board. Running it on a retail Xiaomi Sound Party MDZ-39-DB still requires a board port and a verified way to install and restore firmware.

## What the switch changes

In the reference source, starting Bluetooth or losing the last connection can arm a timer that calls `sys_enter_soft_poweroff`. Reconnecting cancels it. The patch makes `CONFIG_DISABLE_BT_IDLE_SHUTDOWN=1` set the board's `TCFG_AUTO_SHUT_DOWN_TIME` compile-time setting to zero. Both timer registrations then compile out, including the path that replaces an existing timer. The hardware power key and the low-battery shutdown handler use separate paths. [JieLi SoundBox source](https://gitlab.zh-jieli.com/soundbox/novisualization/ac701n_soundbox_sdk)

The demo board ships with its idle timer disabled. The test fixture selects that board and gives it a 900-second timeout before applying the switch. The control therefore exercises a working timer and reproduces the interval Xiaomi documents. Its value is a test setting. Xiaomi's production firmware was unavailable for comparison. [Xiaomi's auto-shutdown description](https://www.mi.com/global/support/faq/details/KA-618044/)

## Reproduce the tests on Windows

Download the pinned SDK and extract the directory containing `sdk/Makefile`. The examples below use `C:\speaker\vendor\sdk` for that directory's `sdk` child and `C:\speaker\kit` for this extracted kit. The tested configuration used Python 3.12, Git, JieLi's Windows toolchain 2.5.3 and TinyCC 0.9.27 for the host tests. [Pinned JieLi SDK archive](https://gitlab.zh-jieli.com/api/v4/projects/363/repository/archive.tar.gz?sha=c7224edcad04e7b0a4831a6f77658589d3ee6e5e&path=sdk) · [JieLi toolchain](https://doc.zh-jieli.com/Tools/zh-cn/dev_tools/dev_env/index.html) · [TinyCC](https://bellard.org/tcc/)

```powershell
$kit = (Resolve-Path 'C:\speaker\kit').Path
$sdk = (Resolve-Path 'C:\speaker\vendor\sdk').Path
py -3 "$kit\verify.py" --sdk "$sdk" --toolchain C:\JL\pi32 --host-cc C:\speaker\tcc\tcc.exe
```

The verifier applies both patches to a temporary source copy. JieLi's compiler preprocesses the timer functions in each configuration. The host test runs those functions against a simulated clock and records timer requests, cancellations and deadline expiry. The verifier also checks how the target code routes Bluetooth events and compares the compiler output for power-button dispatch, manual power-off, battery monitoring and low-battery shutdown. Bluetooth radio operation, physical uptime, battery life and retail-board behavior require hardware tests.

## Link the complete reference firmware offline

Apply the patches once to a fresh reference SDK copy. These commands assume JieLi's default toolchain directory `C:\JL\pi32`. The explicit `offline-elf` target stops after linking. It does not invoke the SDK's device download step. The result is a development-board ELF for inspection.

```powershell
$root = Split-Path -Parent $sdk
git -C "$root" apply --no-index "$kit\disable-bt-idle-shutdown.patch" "$kit\reference-test-fixture.patch"
if ($LASTEXITCODE -ne 0) { throw 'The patches did not apply to this SDK copy.' }
Set-Location -LiteralPath $sdk
$env:Path = (Join-Path $sdk 'tools/utils') + [IO.Path]::PathSeparator + $env:Path
$recipe = (Join-Path $kit 'offline.mk').Replace('\','/')
.\tools\utils\make.exe -f $recipe -j6 BUILD_DIR=objs_control DISABLE_BT_IDLE_SHUTDOWN=0 OUT_ELF=cpu/br28/tools/reference-15min-control.elf offline-elf
if ($LASTEXITCODE -ne 0) { throw 'Control build failed.' }
.\tools\utils\make.exe -f $recipe -j6 BUILD_DIR=objs_keep_on DISABLE_BT_IDLE_SHUTDOWN=1 OUT_ELF=cpu/br28/tools/reference-keep-on.elf offline-elf
```

Each configuration uses its own object directory because the SDK's Makefile does not track changes to command-line definitions. For a non-default toolchain location, also pass `TOOL_DIR=<pi32>/bin`, `SYS_INC_DIR=<pi32>/pi32v2-include` and `SYS_LIB_DIR=<pi32>/pi32v2-lib/r3-large` to both make commands.

## What is still needed for the Xiaomi

A teardown identifies the JL7016C6 Bluetooth processor, two ACM8625P amplifiers for the tweeter and woofer, and an IP2363 power controller. A retail port needs the connections and startup settings for those parts, including the amplifier channel assignments and limits. The public regulatory filing lists the schematic as metadata only. The connected speaker exposed a USB serial port on the PC. A documented retail-board programming and recovery procedure is still missing. Xiaomi directs firmware servicing to its service centers. [Board teardown](https://www.52audio.com/archives/271040.html) · [MDZ-39-DB regulatory exhibits](https://fccid.io/2AIMR-MDZ39DB) · [Xiaomi firmware support](https://www.mi.com/global/support/faq/details/KA-618059/)
