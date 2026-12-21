# YMPC01 WinUSB Driverless Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让 YMPC01 改用 `VID_06CB&PID_C0DE` + MS OS 2.0 实现 Windows 免驱动 WinUSB，并让 cdciapi 同时兼容新设备和真 MPC04。

**Architecture:** 固件侧只改 `usbd_conf.h` 的分支与开关（MS OS 2.0 描述符实现已合规，不改代码）；主机侧在 cdciapi 增加第二个 GUID 并让注册/枚举遍历双 GUID；验证分三层——构建/静态检查自验、真机 Python 脚本验证、最后在本机做端到端验收。

**Tech Stack:** STM32CubeIDE / C（STM32F405）、`manualBuild.py`、Python 3.10+ / pyusb + libusb、MSVC `Release|Win32`（VS2017 v141 或 VS2022 v143）、Windows 10 Pro 19045。

**Spec:** `docs/Driverless/YMPC01_WinUSB_Driverless_Design.md`

## Global Constraints

- VID = `0x06CB`，PID = `0xC0DE`，硬件 ID = `USB\VID_06CB&PID_C0DE`。
- 新接口 GUID = `{9CDDFA60-CA94-4A39-997E-132EE89848B3}`；旧 GUID `{60332741-382B-467D-A0AF-673FF28EA136}` **必须保留**（MPC04 支持）。
- `USE_SYNA_CDCI_INF = 0U`；`YMPC_USB_MS_OS_20_ENABLED = 1U`；vendor code `0x20` 不变；Windows 基线 8.1+。
- USB 类/接口/端点布局冻结：class `0xFF`、1 接口、bulk IN + bulk OUT + interrupt IN。
- 控制器身份仍为 CDCI `identify` 的 `id=0x1F`；不使用 HID 通道。
- cdciapi 产物必须是 **32 位**（与现有 `cdci.exe` 一致），按 `Release|Win32` 构建。
- 文档中不记录 VID 来源相关合规风险（用户决定）。
- 所有任务只做本地提交，**不 push**；远端与推送由用户决定。

## Review Focus

- **旧 GUID 被替换 → 真 MPC04 静默丢失**：Task 6 静态断言旧 GUID 仍在且被注册/枚举；Task 7 用真 MPC04 回归。
- **vendor INF 优先级压过 WCID → 本机装了 Synaptics 驱动仍绑定 SynTP**：Task 5 脚本检查驱动为 inbox WinUSB。
- **OS 描述符按 VID/PID 缓存 → 新固件不表现为 WinUSB**：Task 5 脚本检查新 GUID 已发布；失败时按 Task 5 步骤清缓存重试。
- **dll 位数/配置错误 → cdci.exe 加载失败**：Task 6 产物 PE 头必须是 32 位；Task 7 实际加载验证。
- **烧录了旧 hex → 验不到新固件**：Task 5 烧录前断言 hex 内含 `0x06CB:0xC0DE` 与 `WINUSB`。

---

## File Structure

| 文件 | 职责 |
|---|---|
| `ympc_firmware/Application/USB_DEVICE/Target/usbd_conf.h` | 固件 USB 身份与 WCID 开关的唯一配置源 |
| `ympc_firmware/Application/py_tools/Tests_Libs/test_{winusb_device,usb_device,libusb_wrapper}.py` | 写死的测试 VID/PID 常量 |
| `docs/Driverless/verify_driverless.py` | 真机验收脚本（新建，本次迁移专用） |
| `cdciapi/Sources/CdciOverWinUsb.h` | 两个 GUID 的定义与数组 |
| `cdciapi/Sources/CdciOverWinUsb.cpp` | GUID 注册/注销 + `PopulateList` 枚举 |
| `cdciapi/Sources/CdciEnumerate.cpp` | `CdciStream_CreateForUsbVID_06CB_PID_000F` 设备创建入口 |
| `cdci_console/CDCIApi.dll` | 构建产物替换（不提交源码仓库外的修改） |

---

### Task 1: 固件 USB 身份与 WCID 开关配置

**Files:**
- Modify: `ympc_firmware/Application/USB_DEVICE/Target/usbd_conf.h`

**Interfaces:**
- Consumes: 无
- Produces: 新 VID/PID/GUID 与 WCID 开关，供 Task 2 构建、Task 5 真机验证

- [ ] **Step 1: 修改 `usbd_conf.h` 的 5 处配置**

在 `USE_SYNA_CDCI_INF == 1U` 改为 `0U` 后选中的 `#else` 分支内，精确改为：

```c
#define USE_SYNA_CDCI_INF                        0U
#define YMPC_USB_VID                             0x06CBU
#define YMPC_USB_PID                             0xC0DEU
#define YMPC_USB_MS_OS_20_ENABLED                1U
#define USBD_MS_OS_20_DEVICE_INTERFACE_GUID   "{9CDDFA60-CA94-4A39-997E-132EE89848B3}"
```

`#if` 分支（旧身份）原样保留，仅加注释 `/* deprecated: legacy MPC04 identity */`。`usbd_conf.h:87` 的 `0x20U` vendor code 不动。

- [ ] **Step 2: 静态验证配置**

Run:
```bash
grep -nE 'USE_SYNA_CDCI_INF[[:space:]]+0U|YMPC_USB_VID[[:space:]]+0x06CBU|YMPC_USB_PID[[:space:]]+0xC0DEU|YMPC_USB_MS_OS_20_ENABLED[[:space:]]+1U|9CDDFA60-CA94-4A39-997E-132EE89848B3' ympc_firmware/Application/USB_DEVICE/Target/usbd_conf.h
```
Expected: 5 行全部匹配；旧 `#if` 分支中 `0x06CBU` / `0x000FU` / `0U` 仍存在。

- [ ] **Step 3: 本地提交**

```bash
git add ympc_firmware/Application/USB_DEVICE/Target/usbd_conf.h
git commit -m "ympc: switch to 06CB:C0DE identity and enable MS OS 2.0"
```
（在子仓 `ympc_firmware` 内提交；不 push。）

---

### Task 2: 固件构建与 hex 静态验证

**Files:**
- 无源码改动；产物在 `ympc_firmware/out/release/`（git 忽略）

**Interfaces:**
- Consumes: Task 1 的配置
- Produces: `ympc01-factory-1.0.0.hex`，供 Task 5 烧录

- [ ] **Step 1: 环境自检**

Run: `cd ympc_firmware && python manualBuild.py check`
Expected: `result = READY`（Python / intelhex / STM32CubeIDE 三项齐备）。

- [ ] **Step 2: 构建 release**

Run: `cd ympc_firmware && python manualBuild.py build release`
Expected: 退出码 0；`out/release/` 下生成 `ympc01-boot-1.0.0.hex`、`ympc01-ota-1.0.0.hex`、`ympc01-factory-1.0.0.hex`；post-build 的 `AppImage/BootImage.verify()` 自检通过。

- [ ] **Step 3: hex 内容断言（防止烧错旧产物）**

Run:
```bash
cd ympc_firmware && python -c "
from intelhex import IntelHex
ih = IntelHex('out/release/ympc01-ota-1.0.0.hex')
b = ih.tobinstr()
assert b'\xcb\x06\xde\xc0' in b, 'VID/PID not in device descriptor'
assert b'WINUSB' in b, 'MS OS 2.0 compatible ID missing'
print('hex identity OK')
"
```
Expected: 输出 `hex identity OK`。

- [ ] **Step 4: 无源码改动，不提交**

构建产物已 git 忽略，本任务无提交。

---

### Task 3: py_tools 测试常量同步

**Files:**
- Modify: `ympc_firmware/Application/py_tools/Tests_Libs/test_winusb_device.py`
- Modify: `ympc_firmware/Application/py_tools/Tests_Libs/test_usb_device.py`
- Modify: `ympc_firmware/Application/py_tools/Tests_Libs/test_libusb_wrapper.py`

**Interfaces:**
- Consumes: 无（PID 取值已锁定）
- Produces: 与新固件一致的测试常量，供 Task 5 脚本复用同一套 Libs

- [ ] **Step 1: 替换 3 个文件中的常量**

将 `Test_VID = 0x16CB` 改为 `Test_VID = 0x06CB`，`Test_PID = 0x000F` 改为 `Test_PID = 0xC0DE`。注释中的 "Example vendor ID / product ID" 改为实际值说明。

- [ ] **Step 2: 静态验证**

Run:
```bash
cd ympc_firmware/Application/py_tools/Tests_Libs && grep -nE 'Test_VID|Test_PID' test_winusb_device.py test_usb_device.py test_libusb_wrapper.py
```
Expected: 6 行全部为新值；`grep -r '0x16CB\|0x000F'` 在这 3 个文件中无匹配。

- [ ] **Step 3: 本地提交**

```bash
git add Application/py_tools/Tests_Libs/test_winusb_device.py Application/py_tools/Tests_Libs/test_usb_device.py Application/py_tools/Tests_Libs/test_libusb_wrapper.py
git commit -m "test: align py_tools VID/PID with driverless identity"
```
（在 `ympc_firmware` 子仓内提交。）

---

### Task 4: 真机验证脚本

**Files:**
- Create: `docs/Driverless/verify_driverless.py`

**Interfaces:**
- Consumes: pyusb + libusb（`ympc_firmware/Application/py_tools/Libs/` 已有可复用封装）
- Produces: CLI `python verify_driverless.py`，退出码 0 表示全部通过，供 Task 5 调用

- [ ] **Step 1: 定义脚本接口与检查项**

实现 CLI，固定参数（不依赖外部传参）：
```
VID = 0x06CB
PID = 0xC0DE
NEW_GUID = "{9CDDFA60-CA94-4A39-997E-132EE89848B3}"
```

实现 4 个检查函数，每个返回 `CheckResult(name: str, passed: bool, detail: str)`：

```python
def check_usb_identity() -> CheckResult: ...      # pyusb 扫描到 VID/PID 匹配的设备
def check_interface_guid(guid: str) -> CheckResult: ...  # SetupAPI/注册表能枚举到 NEW_GUID 接口
def check_winusb_binding() -> CheckResult: ...    # 驱动为 inbox winusb.sys，非 SynTP/SynHid
def check_cdci_identify() -> CheckResult: ...     # bulk 写 "identify\n"，读回 XML 含 id="1f"
```

`main()` 依次运行，逐项打印 `[PASS]/[FAIL] name: detail`，全部通过返回 0，否则返回 1。

- [ ] **Step 2: 静态自验（不需真机）**

Run:
```bash
python -m py_compile docs/Driverless/verify_driverless.py
python docs/Driverless/verify_driverless.py --help
```
Expected: 编译无错误。`--help` 若未实现则跳过，仅要求 `py_compile` 通过。

- [ ] **Step 3: 本地提交**

```bash
git add docs/Driverless/verify_driverless.py
git commit -m "docs: add driverless hardware verification script"
```
（在 Home 仓提交；不 push。）

---

### Task 5: 烧录与真机验证

**Files:**
- 无源码改动；使用 Task 2 的 hex 与 Task 4 的脚本

**Interfaces:**
- Consumes: Task 2 的 `ympc01-factory-1.0.0.hex`、Task 4 的 `verify_driverless.py`
- Produces: 真机验证 PASS 记录，供 Task 7 端到端验收

- [ ] **Step 1: 确认调试器连接**

`flash_ympc_factory_hex.bat` 使用 `port=SWD`（`:22,26,31`）。确认 ST-Link/SWD 已连接真机；若仅 USB 连接，先接调试器再继续。

- [ ] **Step 2: 烧录**

Run（在 `ympc_firmware` 目录）:
```bash
Tools\flash_ympc_factory_hex.bat out\release\ympc01-factory-1.0.0.hex
```
Expected: 输出 `[OK] Flash success`，退出码 0（全片擦除 → 写入 → 回读校验 → 复位）。

- [ ] **Step 3: 运行真机验证脚本**

Run:
```bash
python docs/Driverless/verify_driverless.py
```
Expected: 4 项全部 `[PASS]`，退出码 0。

- [ ] **Step 4: 失败时的定向处理（仅失败时执行）**

- `check_interface_guid` FAIL：Windows 缓存了旧描述符 → 在设备管理器卸载该设备并勾选删除驱动，或重插后重试一次。
- `check_winusb_binding` FAIL：确认本机 Synaptics INF 未命中 `VID_06CB&PID_C0DE`；若命中，换一个生僻 PID 并回到 Task 1/2 重做。
- `check_cdci_identify` FAIL：检查 bulk 端点是否被其他进程占用，重跑一次。

- [ ] **Step 5: 无源码改动，不提交**

---

### Task 6: cdciapi 双 GUID 改造与构建

**Files:**
- Modify: `cdciapi/Sources/CdciOverWinUsb.h`
- Modify: `cdciapi/Sources/CdciOverWinUsb.cpp`
- Modify: `cdciapi/Sources/CdciEnumerate.cpp`

**Interfaces:**
- Consumes: 无（与固件任务无依赖）
- Produces: 同时枚举旧/新 GUID 的 DLL，供 Task 7 替换与验收

- [ ] **Step 1: 定义第二个 GUID 与数组**

在 `CdciOverWinUsb.h:29-31` 邻近新增：
```cpp
DEFINE_GUID(GUID_CDCI_OVER_WINUSB_YMPC01,
    0x9cddfa60, 0xca94, 0x4a39, 0x99, 0x7e, 0x13, 0x2e, 0xe8, 0x98, 0x48, 0xb3);
```
并建立一个静态数组 `const LPCGUID g_CdciWinUsbGuids[] = { &GUID_CDCI_OVER_WINUSB_DRIVER, &GUID_CDCI_OVER_WINUSB_YMPC01 };`（`CdciOverWinUsb.cpp:2` 的 `INITGUID` 已保证 storage 生成）。

- [ ] **Step 2: 注册/注销双 GUID**

在 `CdciOverWinUsb.cpp:73-75` 的 `StaticInitialize()` 与 `:83` 的 `StaticUninitialize()` 中，用 `g_CdciWinUsbGuids` 循环调用原有的 `CdciController_RegisterControllerGuid` / 注销函数。两者都标记 `eConnectionType_Mpc`。

- [ ] **Step 3: 枚举双 GUID**

将 `CdciOverWinUsb.cpp:1821-1889` 的 `PopulateList()` 循环体改为遍历 `g_CdciWinUsbGuids`；每轮重新计算 `numMPC` 以保持描述符索引唯一；`SetupDiDestroyDeviceInfoList`（`:1888`）每轮执行。

- [ ] **Step 4: 设备创建入口支持双 GUID**

将 `CdciEnumerate.cpp:343` 的 `GetUsbControllerPath(&GUID_CDCI_OVER_WINUSB_DRIVER, ...)` 改为遍历 `g_CdciWinUsbGuids`，找到路径后跳出，再进入 MPC02 回退（`:357`）。

- [ ] **Step 5: 回退路径（可选但建议）**

`CdciOverWinUsb.cpp:376` 的 `OpenEndPointHandles()` 回退同样遍历 `g_CdciWinUsbGuids`。

- [ ] **Step 6: 静态验证**

Run:
```bash
cd cdciapi && grep -rn '60332741\|9CDDFA60\|9cddfa60' Sources/CdciOverWinUsb.h Sources/CdciOverWinUsb.cpp Sources/CdciEnumerate.cpp | head -20
```
Expected: 旧 GUID 定义仍在、新 GUID 定义存在、且注册/枚举/创建三处都引用了数组。

- [ ] **Step 7: 构建 32 位 DLL**

Run（在 `cdciapi/Sources`）:
```bash
BuildAll.bat release
```
Expected: 退出码 0；构建 `Release|Win32`（脚本 `:x32` 段固定 x86）。在 `cdciapi` 下定位新生成的 `CDCIApi.dll`，用 PE 头确认 32 位（`file` 输出 `Intel i386`）。若工具集缺失，按本机已有 VS 调整（v141/v142），但**平台保持 x86**。

- [ ] **Step 8: 本地提交**

```bash
git add Sources/CdciOverWinUsb.h Sources/CdciOverWinUsb.cpp Sources/CdciEnumerate.cpp
git commit -m "feat: enumerate both MPC04 and driverless YMPC01 GUIDs"
```
（在 `cdciapi` 子仓提交；不 push。）

---

### Task 7: 替换 DLL 与本机端到端验收

**Files:**
- Modify（产物替换）: `cdci_console/CDCIApi.dll`

**Interfaces:**
- Consumes: Task 5 的真机 PASS、Task 6 的 32 位 DLL
- Produces: 验收 #1–#5 的通过记录

- [ ] **Step 1: 替换 DLL**

把 Task 6 构建出的 32 位 `CDCIApi.dll` 复制到 `cdci_console/CDCIApi.dll`（保留 `cdci.exe` 不动）。

- [ ] **Step 2: 验证 DLL 位数**

Run: `file cdci_console/CDCIApi.dll`
Expected: `PE32 ... Intel i386`，与 `cdci.exe` 一致。

- [ ] **Step 3: 验收 #3 — 新设备可识别**

Run: `cdci_console/cdci.exe --version`（或交互模式下 `identify`）
Expected: 能连接新 YMPC 设备，`identify` 返回 `id="1f"`。

- [ ] **Step 4: 验收 #4 — MPC04 回归**

由用户连接真 MPC04 到本机，运行 `cdci.exe` 枚举。
Expected: MPC04 仍出现在设备列表中（旧 GUID 路径未丢）。

- [ ] **Step 5: 验收 #1/#2/#5**

本机已装 Synaptics 驱动，Task 5 脚本已证明：硬件 ID 为 `USB\VID_06CB&PID_C0DE`、绑定 inbox `winusb.sys`、无需 INF/Zadig、不依赖 HID。此处复核脚本输出一次即可。

- [ ] **Step 6: 无源码改动，不提交**

`cdci_console` 不是 git 仓，产物替换不提交。

---

## Self-Review

- **Spec coverage**: Task 1 ↔ §5 固件配置；Task 2 ↔ §5 构建；Task 3 ↔ §5 测试常量；Task 4/5 ↔ §11 真机脚本与验收 #1/#2；Task 6 ↔ §6 cdciapi 改动；Task 7 ↔ §7 验收 #3/#4/#5。无遗漏。
- **Step scan**: 每步只产出一件可检查的东西；配置值、GUID 字节、命令与断言均来自 spec，无 "TBD"。
- **Type consistency**: `CheckResult(name, passed, detail)` 在 Task 4 定义并被 Task 5 使用；`g_CdciWinUsbGuids` 在 Task 6 定义并被同任务三处使用。
- **Review Focus**: 5 条风险均已落到 Task 5/6/7 的具体检查或回归。
- **Proportion**: 计划长度与 spec 相当，无代码转写。
