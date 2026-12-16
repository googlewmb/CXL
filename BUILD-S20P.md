# S20P AX6000 完整项目构建

在 Actions 运行 **padavanonly-24.10_CLX-S20P**（`.github/workflows/padavanonly-24.10_CLX-S20P.yml`）。编译及输出检查成功后，固件上传到本次运行的 artifact 和 Release；诊断日志无论成功失败都会单独上传。

构建使用项目的全部七项输入：

| 输入 | 实际用途 |
| --- | --- |
| config.buildinfo | 原始功能选择，经过 defconfig 并生成差异报告；已知实际软件包被取消时停止构建，最终核对镜像 manifest，未知包候选单独列出供审阅 |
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
