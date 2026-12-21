# YMPC01 WinUSB 免驱动改造 — 设计与决策记录

> 状态：**设计已确认，尚未实施**。本文件只记录调研结论与决策，不修改任何源码或配置。
> 调研基线：`README.md`、`ympc_firmware`（分支 `ympc`, tag `v1.0.0`）、`cdciapi`（分支 `yitoa_devel`, tag `CDCIApi_v2_1_0_38`）。

## 1. 背景与目标

现状：YMPC01 通过模拟 MPC04 的 USB 身份（`VID_06CB&PID_000F`）复用 `MPC04_Win_Drivers` 的 WinUSB INF 驱动。

目标：

1. 改变 USB 身份，使设备不再命中 MPC04 的 INF 硬件 ID 绑定；
2. 启用 MS OS 2.0 描述符，让 Windows 自动绑定 inbox `winusb.sys`，实现免驱动；
3. 改造 `cdciapi`，使其同时支持新免驱设备和现网真 MPC04。

控制流保持不变：`cdci.exe → CDCIAPI.dll → WinUSB → YMPC01`。

## 2. 已锁定决策

| 编号 | 决策项 | 结论 |
|---|---|---|
| Q1 | 改动目的 | 避开 MPC04 驱动绑定冲突 + 身份与 MPC04 区分；不是纯表面改名 |
| Q2 | 免驱动方式 | MS OS 2.0 自动绑定 WinUSB；不用 Zadig/INF，不用 HID 类 |
| Q3 | 设备去向 | 小批量商用，交付客户工厂（非自有工厂） |
| Q4 | Windows 基线 | 仅 Win8.1+；不补 MS OS 1.0（`MSFT100`/`0xEE`） |
| Q5/Q9 | 主机侧 | 接受改造 cdciapi；GUID 重新生成 |
| Q6 | MPC04 | 必须继续支持真 MPC04 → 双 GUID 共存 |
| Q8 | USB 布局 | 类 `0xFF`、1 接口、bulk IN/OUT + interrupt IN、端点/FIFO 全部不变 |
| Q10 | HID 通道 | 不使用 → `CdciStreamBasedHidTransaction.cpp:1263` 等 VID 校验无需改动 |
| Q11/Q16 | 身份取值 | VID 沿用 `0x06CB`，PID 改为生僻值 `0xC0DE` |
| Q12 | 存量设备 | 不存在旧 YMPC 现场设备，无需兼容旧 YMPC |
| Q13/Q15 | 固件分支 | 使用 `USE_SYNA_CDCI_INF` 的 `#else` 分支并做必要修改；旧分支原样保留（deprecated） |
| Q14/Q18 | GUID 与文档 | 新 GUID 由本方案生成并同步；文档置于根目录 `docs/Driverless/` |
| Q17 | 风险记录 | 按用户要求，本文件不记录 VID 来源相关的合规风险 |
| Q19 | 验收 | 以第 7 节五条为准 |

## 3. 调研结论（已验证事实）

- 固件的 MS OS 2.0 描述符实现**符合规范，无需修改代码**：BOS/platform capability（`usbd_msos20.c:39-59`）、vendor request 处理（`usbd_ypmc.c:248-269`，`0xC0`/`bRequest=0x20`/`wIndex=7`）、`WINUSB` compatible ID（`:76`）、`DeviceInterfaceGUIDs` REG_MULTI_SZ（`:84-89`）、静态长度断言（`:126-140`）均正确。
- 真正阻塞点是开关：`YMPC_USB_MS_OS_20_ENABLED` 在**两个分支中均为 `0U`**（`usbd_conf.h:57/63`）；`USBD_MS_OS_20_ENABLED`（`:86`）只是别名。
- **`#else` 分支陷阱**：当前为 `0x26CB / 0x000F / 0U`（`usbd_conf.h:59-60,63`）。只把 `USE_SYNA_CDCI_INF` 设为 0，会得到既不命中旧 INF、也没有 WCID 的未知设备。必须同时改 VID、PID、OS 2.0 开关。
- `cdciapi` **按接口 GUID 枚举，不按 VID/PID 匹配**：`CdciOverWinUsb.h:29-31` 的 `{60332741-...}`；`CdciStream_CreateForUsbVID_06CB_PID_000F`（`CdciEnumerate.cpp:334-372`）函数体内无 ID 检查。
- 控制器身份来自 CDCI `identify` 响应（`device.c:416`，`id=0x1F`），与 USB ID 无关，换 ID 不影响识别。
- cdciapi 的 PnP 管理层本身按 GUID 做 map（`CdciControllerManager.cpp:1162-1192,1278-1289,1391-1407`），多 GUID 注册无需改动该层。
- 公开 USB ID 库中 `0x06CB` 已登记 PID：`0001/0002/0003/0005/0006/0007/0008/0009/000E/0010/0013/009A/00A2/00B7/00BD/00C7/00CB/00FC/019F/0AC3/2970`；另有 HID 类 `0AF8/1AC3/1D10/2819/2968/5710/6E21/73F4-73F6/81A7/7A13`。选定 `0xC0DE` 未在这些记录中出现，且远离其常用段。

## 4. 最终取值

| 项目 | 值 |
|---|---|
| VID | `0x06CB` |
| PID | `0xC0DE` |
| 硬件 ID | `USB\VID_06CB&PID_C0DE` |
| 新设备接口 GUID | `{9CDDFA60-CA94-4A39-997E-132EE89848B3}` |
| 保留的旧 GUID | `{60332741-382B-467D-A0AF-673FF28EA136}`（真 MPC04） |
| bcdUSB | `0x0210`（由 OS 2.0 开关自动切换，`usbd_desc.c:155-165`） |
| Windows 基线 | Win8.1+ |
| CDCI 身份 | `id=0x1F`，`PRODUCT_VERSION 0x100` |

## 5. 固件改动清单（`ympc_firmware`）

| 文件:行 | 当前 | 改为 |
|---|---|---|
| `Application/USB_DEVICE/Target/usbd_conf.h:40` | `#define USE_SYNA_CDCI_INF 1U` | `0U`（选择 `#else` 分支） |
| `usbd_conf.h:59` | `#define YMPC_USB_VID 0x26CBU` | `0x06CBU` |
| `usbd_conf.h:60` | `#define YMPC_USB_PID 0x000FU` | `0xC0DEU` |
| `usbd_conf.h:63` | `#define YMPC_USB_MS_OS_20_ENABLED 0U` | `1U` |
| `usbd_conf.h:89` | `USBD_MS_OS_20_DEVICE_INTERFACE_GUID "{D8A6B6D4-...}"` | `"{9CDDFA60-CA94-4A39-997E-132EE89848B3}"` |

不变（已确认无需改）：`usbd_msos20.c` 描述符、`usbd_ypmc.c` vendor 请求处理、`usbd_conf.h:87` vendor code `0x20`、USB 类/接口/端点/FIFO/字符串/序列号、Bootloader、`Ympc.ioc`（其中 `0x483/0x5750` 是失效的 CubeMX 默认值，不是产物身份来源）。旧 `#if` 分支保持原样，标注 deprecated，供备件/返修使用。

配套（非固件产物）：`Application/py_tools/Tests_Libs/` 下 `test_winusb_device.py:9-10`、`test_usb_device.py:17-18`、`test_libusb_wrapper.py:9-10` 中写死的 `Test_VID = 0x16CB` / `Test_PID = 0x000F` 需同步改为 `0x06CB` / `0xC0DE`（注意测试脚本原本的 `0x16CB` 就与固件的 `0x06CB` 不一致）。

构建：`python manualBuild.py check` → `python manualBuild.py build release`。

## 6. cdciapi 改动清单

| 文件:行 | 改动 |
|---|---|
| `Sources/CdciOverWinUsb.h:29-31` | 新增第二个 `DEFINE_GUID`（新 GUID，`INITGUID` 已由 `CdciOverWinUsb.cpp:2` 定义，storage 会自动生成）；建立一个包含 `[旧, 新]` 两个 `LPCGUID` 的静态数组 |
| `Sources/CdciOverWinUsb.cpp:73-75` | `StaticInitialize()` 同时注册两个 GUID |
| `Sources/CdciOverWinUsb.cpp:83` | `StaticUninitialize()` 同时注销两个 GUID |
| `Sources/CdciOverWinUsb.cpp:1821-1889` | `PopulateList()` 遍历两个 GUID；每轮重新计算 `numMPC` 以保持描述符索引唯一；`SetupDiDestroyDeviceInfoList` 每轮执行 |
| `Sources/CdciEnumerate.cpp:343` | `CdciStream_CreateForUsbVID_06CB_PID_000F()` 对两个 GUID 循环调用 `GetUsbControllerPath`，再进入 MPC02 回退（`:357`） |
| `Sources/CdciOverWinUsb.cpp:376`（可选） | `OpenEndPointHandles()` 回退路径同样尝试两个 GUID |

无需改动：PnP 管理层、描述符 map、序列号/产品 ID 解析、端点发现（`CdciOverWinUsb.cpp:438-492`）、HID vendor ID 校验（不使用 HID 通道）、`IsSameController()`（`:545`，无调用点）。

构建后需用新 DLL 替换 `cdci_console/CDCIApi.dll`；`cdci.exe` 动态加载 DLL，无需改动。

## 7. 验收标准

1. 典型客户现场 PC（已装 Synaptics 驱动）插入新设备后，设备管理器显示 WinUSB 设备、无感叹号，硬件 ID 为 `USB\VID_06CB&PID_C0DE`；
2. 不安装任何 INF / Zadig 即可完成上述绑定；
3. `cdci.exe` 能枚举新设备并 `identify` 到 `id=0x1F`；
4. 同一份 DLL 仍能枚举到真 MPC04（双 GUID 共存）；
5. 全流程不依赖 HID 通道。

## 8. 现场核验要点

公开 USB ID 库并不完备（`000F`/`0016` 也未登记却被 INF 占用）。因此选定 PID 后，仍需在每个客户现场的代表性 PC 镜像上核验：

- 设备管理器中的硬件 ID 确实是 `USB\VID_06CB&PID_C0DE`；
- 绑定驱动是 `winusb.sys`，而不是 `SynTP.sys` / `SynHid.sys` 等；
- 若某现场镜像出现冲突，换另一个生僻 PID 并重复核验。

## 9. 技术风险与后续

- **双 GUID 共存**：旧 GUID 不能被新 GUID 替换，否则真 MPC04 会被一并抛弃；实施时务必保留注册与枚举两处旧路径。
- **Windows 缓存**：OS 描述符结果按 VID/PID 缓存在 `UsbFlags\osvc`；本次使用全新 PID，等价于全新设备，正常不会命中旧缓存。若同一台机器曾以 `0x06CB:0xC0DE` 枚举过非 WCID 设备，需清 registry 或再改 bcdDevice。
- **DLL 同步**：主机侧只改源码不算完成，必须把新 DLL 放到 `cdci_console/`，否则验证用的还是旧库。

## 10. 实施边界

本文档阶段**未修改任何源码、配置或二进制**。实施需用户另行确认；实施顺序建议：固件配置 → 编译验证 → cdciapi 双 GUID → 替换 DLL → 现场核验。

## 11. 执行计划的结构决策（Approaches）

### 备选方案
- **A（选定）**：分层推进，任务自带局部验证。大多数任务用"构建成功 + 静态检查"自验；真实设备验证集中在固件完成后的一个任务，用 Python 脚本完成。任务依赖单向，无倒置。
- **B**：每个任务都要求真机验证。门禁最严，但任务间互相等待，会产生依赖倒置。
- **C**：先写可复用验证框架，所有任务都跑它。最规范，但引入 spec 之外的新工具，且与"独立可验证"不等价。

### 选定方案的依赖方向
```
T1 固件配置 → T2 固件构建 → T3 真机验证（Python 脚本） → T7 现场验收
T4 测试常量同步（独立、静态可验）
T5 cdciapi 双 GUID → T6 替换 DLL ────────────────────────┘
```
依赖只从上游到下游；T1/T4/T5 的验证都不依赖 T3/T6/T7。

### 真机验证脚本（本次决定）
- 位置：`docs/Driverless/verify_driverless.py`（本次迁移的验证工具，不进 `py_tools` 常驻测试集）——这是我的决定，理由是脚本绑定本次 VID/PID 与 GUID，作为迁移验收工具比常驻测试更合适。
- 验证内容：设备枚举、硬件 ID `USB\VID_06CB&PID_C0DE`、驱动为 inbox `winusb.sys`、MS OS 2.0 描述符（compatible ID = `WINUSB`、`DeviceInterfaceGUIDs` = 新 GUID）、CDCI `identify` 返回 `id=0x1F`。
- 运行方式：连接烧录新固件的真机后执行；输出逐项 PASS/FAIL。

## 12. 环境事实与 Builder Check 回复

以下为 reviewer 提出、已由用户确认或本机实测的事实，供计划直接使用：

- **Windows 基线**：本机实测 Windows 10 Pro `10.0.19045`（22H2），满足 Win8.1+ 基线；WCID 路径适用。
- **YMPC01 真机**：存在且已连接本机，T3 可直接执行。
- **Synaptics 驱动环境**：本机已安装 MPC04 驱动，验收 #1（验证不冲突、绑定 inbox `winusb.sys`）可在本机完成。
- **真 MPC04**：存在但未连接本机，需要时由用户连接；验收 #4（双 GUID 回归）可在本机完成，T7 需包含"连接 MPC04"这一步。
- **T7 归属**：在本机执行，属内部任务，非客户现场任务。

**Builder 自行决定**：cdciapi 按 `Release|Win32` 构建，与现有 `cdci_console/CDCIApi.dll` 的 32 位一致；构建工具集（v141/v142）可用性作为风险记录，不改计划结构。
