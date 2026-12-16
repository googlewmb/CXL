# S20P AX6000 完整项目构建

在 Actions 运行 **S20P AX6000 complete project build**。编译成功后下载本次运行的固件 artifact；诊断日志无论成功失败都会单独上传。

构建使用项目的全部七项输入：

| 输入 | 实际用途 |
| --- | --- |
| config.buildinfo | 原始功能选择，经过 defconfig 并生成差异报告；已知实际软件包被取消时停止构建 |
| diy-part1.sh | 克隆项目应用源码并加入第三方 feeds |
| diy-part2.sh | 合并重复配方、约束来源、安装依赖与 OpenClash 内核 |
| feeds.conf.default | 基础 feeds，保留项目自定义扩展 |
| fix.patch | 检查旧补丁是否适用，逐段映射当前 clx,s20p 原生实现，归档原件和 SHA256；不把旧板名或其它设备改动强行套入当前内核 |
| clx_s20p_device_tree.dts | 真实 dtc 编译并验证内存、eMMC、端口、PHY、MAC 和 GPIO；按用户确认的本机导出 DTS 将 USB VBUS 调整为 GPIO24，保留当前内核 HNAT/WARP 和绑定 |
| MT7986_iPAiLNA_EEPROM_AX6000.bin | 校验完整 2 MiB 原件 SHA256，只打包驱动使用的首 4 KiB；运行时保留本机 factory 的 Wi-Fi/WAN/LAN MAC，校验失败使用原校准 |

源码和官方修复固定到 workflow 中的提交。内核补丁必须完整重放、刷新，再从干净源码严格验证。编译会保存源码提交、最终配置、输入校验和及硬件比较报告。

默认 LAN 地址为 192.168.6.1，主题为 Fluent。完整首次编译需要数小时。成功只说明自动编译及检查通过；启动、各端口、双频 Wi-Fi、USB 供电、加速和稳定性还需要本机实测。EEPROM 原文件不是升级镜像，不应写入 factory 分区。
