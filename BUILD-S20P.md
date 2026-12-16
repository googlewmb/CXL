# S20P AX6000 完整项目构建

在 Actions 运行 **padavanonly-24.10_CLX-S20P**（`.github/workflows/padavanonly-24.10_CLX-S20P.yml`）。编译及输出检查成功后，固件上传到本次运行的 artifact 和 Release；诊断日志无论成功失败都会单独上传。

构建使用项目的全部七项输入：

| 输入 | 实际用途 |
| --- | --- |
| config.buildinfo | 原始功能选择，经过 defconfig 并生成差异报告；实际软件包被取消或请求符号在包元数据及递归 Kconfig 中不存在时停止构建，最终核对镜像 manifest |
| diy-part1.sh | 克隆项目应用源码并加入第三方 feeds |
| diy-part2.sh | 合并重复配方、约束来源、安装依赖与 OpenClash 内核 |
| feeds.conf.default | 基础 feeds，保留项目自定义扩展 |
| fix.patch | 检查旧补丁是否适用，逐段映射当前 clx,s20p 原生实现，归档原件和 SHA256；不把旧板名或其它设备改动强行套入当前内核 |
| clx_s20p_device_tree.dts | 真实 dtc 编译并验证内存、eMMC、端口、PHY、MAC 和 GPIO；依据项目提供的 DTS 将 USB VBUS 从上游 GPIO17 调整为 GPIO24，保留当前内核 HNAT/WARP 和绑定；GPIO差异需实机验证 |
| MT7986_iPAiLNA_EEPROM_AX6000.bin | 校验完整 2 MiB 原件 SHA256，只打包驱动使用的首 4 KiB；运行时保留本机 factory 的 Wi-Fi/WAN/LAN MAC，校验失败使用原校准 |

设备源码固定到 `SmartRouterZone/CLX-S20P` 的 `24.10-mtk-k6.6` 分支提交 `ccd815d5cbc58d97a74e6bf479ede093423798a1`，保留该源的 Linux 6.6.144 内核及配套补丁。编译执行显式 `make world`，会保存源码和应用源提交、最终配置、输入校验和及硬件比较报告。第三方应用和 feeds 仍按项目脚本拉取，其实际提交记录在 `package-source-commits.txt`。

`EEPROM` 默认且必须为 `true`，表示使用全部项目输入。驱动使用 7.6.7.3 / MT7986 20260601 固件与 BIN 模式。构建会运行 EEPROM 的 MAC 保留、校准损坏回退、MAC 无效回退及拒绝短文件/错误芯片测试；读取原机 factory 校准，不写入该分区。旧 `CONFIG_MTK_MT7986_NEW_FW` 不存在于此源码，不再用于判断 EEPROM 状态。

升级镜像必须为 `*clx_s20p*sysupgrade.bin`，通过 `fwtool` 检查 `supported_devices` 包含 `clx,s20p`，并通过请求包的最终镜像清单检查。失败运行只上传诊断，不发布固件。

默认 LAN 地址为 192.168.6.1，主题为 Fluent。完整首次编译需要数小时。成功只说明自动编译及检查通过；启动、各端口、双频 Wi-Fi、USB 供电、加速和稳定性还需要本机实测。EEPROM 原文件不是升级镜像，不应写入 factory 分区。

## 全部文件的用途与审查

`all-project-files.sha256` 记录每个 Git 跟踪文件，包含文档、工作流、测试和完整 BIN。七项设备输入按上表参与构建；其余文件按各自作用执行或核查，不把说明文档当作可执行代码。

| 文件 | 用途与检查 |
| --- | --- |
| `.github/workflows/padavanonly-24.10_CLX-S20P.yml` | 完整 Linux 构建、回归测试、最终 DTB/板型/包清单/校验和检查，成功后上传固件 |
| `.github/workflows/preflight.yml` | push、PR、手动运行脚本语法、工作流和 EEPROM 检查及离线回归测试 |
| `.github/workflows/main.yml` | 独立维护任务，保留最近 5 个 Release、30 天运行记录及源标签，避免原先每天清空构建证据 |
| `scripts/s20p-install-eeprom.py` | 输入完整性、Wi-Fi 驱动/BIN 模式及保留设备 MAC 的运行时助手安装 |
| `scripts/s20p-test-eeprom.py` | 实际助手的 MAC 保留、损坏回退和拒绝非法输入测试 |
| `scripts/s20p-hardware.py` | 编译项目 DTS、映射旧补丁意图并验证最终镜像使用的 DTB |
| `scripts/s20p-config-report.py` | 递归读取包 Kconfig，拒绝缺包或失效符号，生成配置和最终包清单差异报告 |
| `tests/test_s20p_config_report.py` | 包丢失、Kconfig 引用、ABI 和最终清单回归 |
| `tests/test_s20p_recipes.py` | SmartDNS 去重和唯一子包保护回归 |
| `firmware/EEPROM.txt` | 原始校准输入说明，随全部文件清单审查；不是刷机指令 |
| `.gitattributes` | 脚本/文本 LF 行尾及 BIN 二进制处理规则 |
| `.gitignore` | 忽略 Python 缓存，防止构建中间物污染输入 |
| `BUILD-S20P.md` | 使用方法、文件用途、验证范围和实机验证边界 |

2026-12-16 审查修复：SmartDNS 重复配方导致 DIY2 提前退出；Modem 缺少 ndisc6/rdisc6 及旧下载地址失效；eMMC 插件依赖当前 LuCI 不存在的 luci-js-deps；不存在的软件包可能被静默忽略；最终 DTB 缺少核验。保留独立 SmartDNS 来源，若去重会丢失唯一子包则停止；记录临时导入 Vantage/Fluent/Modem 的来源提交到 `imported-source-commits.txt`。

本地静态检查和回归测试通过不等于完整固件编译成功。应以修复提交对应的 Actions `make world` 成功、最终镜像检查成功和可下载产物为构建完成证据。
