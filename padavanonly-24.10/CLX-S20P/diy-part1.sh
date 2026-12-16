#!/bin/bash
set -eo pipefail
#
# nss
# 第三方插件源码
#

echo "DIY1 - 下载第三方插件"

# Subdirectory imports lose their .git metadata when the temporary clone is
# removed. Record their exact source revisions before moving the recipes.
IMPORT_LOG_DIR="${GITHUB_WORKSPACE:-$PWD}/build-logs"
mkdir -p "$IMPORT_LOG_DIR"
IMPORTED_SOURCE_LOG="$IMPORT_LOG_DIR/imported-source-commits.txt"
printf 'repository_url\tcommit\timported_package_directories\n' > "$IMPORTED_SOURCE_LOG"
record_imported_source()
{
    local directory="$1"
    local url commit
    shift
    url=$(git -C "$directory" remote get-url origin)
    commit=$(git -C "$directory" rev-parse HEAD)
    printf '%s\t%s\t%s\n' "$url" "$commit" "$*" >> "$IMPORTED_SOURCE_LOG"
}

mkdir -p package/myapp
cd package/myapp

# OpenClash
git clone -b master --depth 1 \
https://github.com/vernesong/OpenClash.git \
openclash

# HomeProxy
git clone -b master --depth 1 \
https://github.com/immortalwrt/homeproxy.git \
homeproxy

# SmartDNS 核心（官方 OpenWrt 软件包）
# 上游核心源码：https://github.com/pymumu/smartdns
# OpenWrt 软件包：https://github.com/pymumu/openwrt-smartdns
git clone -b master --depth 1 \
https://github.com/pymumu/openwrt-smartdns.git \
smartdns

# SmartDNS LuCI 管理界面
git clone -b master --depth 1 \
https://github.com/pymumu/luci-app-smartdns.git \
luci-app-smartdns

# MosDNS
git clone -b v5 --depth 1 \
https://github.com/sbwml/luci-app-mosdns.git \
mosdns

# V2Ray GeoData
#git clone --depth 1 \
#https://github.com/sbwml/v2ray-geodata.git \
#v2ray-geodata

# H68K / jjm2473
git clone -b master --depth 1 \
https://github.com/jjm2473/luci-app-oled.git \
luci-app-oled

git clone -b main --depth 1 \
https://github.com/jjm2473/lcdsimple.git \
lcdsimple

git clone -b dev --depth 1 \
https://github.com/jjm2473/luci-app-diskman.git \
luci-app-diskman

git clone -b dev7 --depth 1 \
https://github.com/jjm2473/OpenAppFilter.git \
OpenAppFilter

# NATMap 后端
git clone -b master --depth 1 \
https://github.com/muink/openwrt-natmapt.git \
natmapt

# STUNTMAN 客户端
git clone -b master --depth 1 \
https://github.com/muink/openwrt-stuntman.git \
stuntman

# NATMap LuCI
git clone -b master --depth 1 \
https://github.com/muink/luci-app-natmapt.git \
luci-app-natmapt

# Lucky
#git clone -b main --depth 1 \
#https://github.com/gdy666/luci-app-lucky.git \
#lucky

# TimeControl
#git clone -b main --depth 1 \
#https://github.com/sirpdboy/luci-app-timecontrol.git \
#timecontrol

# Nikki
git clone -b main --depth 1 \
https://github.com/nikkinikki-org/OpenWrt-nikki.git \
nikki

# Momo
#git clone -b main --depth 1 \
#https://github.com/nikkinikki-org/OpenWrt-momo.git \
#momo

# Aurora
#git clone -b master --depth 1 \
#https://github.com/eamonxg/luci-theme-aurora.git \
#aurora

# HelloWorld
#git clone -b master --depth 1 \
#https://github.com/fw876/helloworld.git \
#helloworld

# PassWall Packages
git clone -b main --depth 1 \
https://github.com/Openwrt-Passwall/openwrt-passwall-packages.git \
passwall-packages

# PassWall
git clone -b main --depth 1 \
https://github.com/Openwrt-Passwall/openwrt-passwall.git \
passwall

# PassWall2
#git clone -b main --depth 1 \
#https://github.com/Openwrt-Passwall/openwrt-passwall2.git \
#passwall2


###############################################################################
# eMMC-Health
# 来源：https://github.com/adminchenyu/eMMC-Health
# LuCI 软件包：luci-app-emmc-health
# 用于检测 eMMC 品牌、型号、容量、空间使用情况及健康状态
# 支持 Life Time A/B、Pre EOL、MMC 标准和 EXT_CSD 信息
# 适用于 iStoreOS / OpenWrt
###############################################################################

echo
echo "========================================"
echo "下载 eMMC-Health"
echo "========================================"

git clone -b main --depth 1 \
https://github.com/adminchenyu/eMMC-Health.git \
luci-app-emmc-health

# 检查软件包 Makefile
if [ ! -f luci-app-emmc-health/Makefile ]; then
    echo "ERROR: eMMC-Health Makefile 不存在"
    exit 1
fi

# 检查软件包名称
if ! grep -q '^PKG_NAME:=luci-app-emmc-health$' \
    luci-app-emmc-health/Makefile; then
    echo "ERROR: eMMC-Health 软件包名称不正确"
    exit 1
fi

# 检查核心程序
for file in \
    root/usr/libexec/emmc-health \
    root/usr/libexec/emmc-health-install-mmc \
    root/usr/share/luci/menu.d/luci-app-emmc-health.json \
    root/usr/share/rpcd/acl.d/luci-app-emmc-health.json \
    htdocs/luci-static/resources/view/emmc-health.js
do
    if [ ! -f "luci-app-emmc-health/$file" ]; then
        echo "ERROR: eMMC-Health 缺少必要文件: $file"
        exit 1
    fi
done

echo
echo "eMMC-Health 软件包版本信息："

grep -E '^PKG_(NAME|VERSION|RELEASE|ARCH|LICENSE):=' \
    luci-app-emmc-health/Makefile

echo "eMMC-Health 检查通过"

# LuCI 24.10 ships the view/fs JavaScript modules in luci-base. The newer
# luci-js-deps split package is absent from this branch; keep luci-base/rpcd.
sed -i '/^[[:space:]]*DEPENDS[[:space:]]*:=/s/[[:space:]]+luci-js-deps\([[:space:]]\|$\)/\1/g' \
    luci-app-emmc-health/Makefile


###############################################################################
# Vantage LuCI 主题 + 仪表盘
# 来源：https://github.com/anothaDev/luci-theme-vantage
# 包含：
# luci-theme-vantage 主题
# luci-app-vantage   实时网络状态仪表盘
###############################################################################

echo "下载 anothaDev/luci-theme-vantage"

VANTAGE_TMP=".luci-theme-vantage-src"

git clone -b main --depth 1 \
https://github.com/anothaDev/luci-theme-vantage.git \
"$VANTAGE_TMP"

# 检查两个软件包目录是否存在
for pkg in luci-theme-vantage luci-app-vantage; do
    if [ ! -d "$VANTAGE_TMP/$pkg" ]; then
        echo "ERROR: Vantage 仓库缺少软件包目录: $pkg"
        exit 1
    fi

    if [ -e "$pkg" ] || [ -L "$pkg" ]; then
        echo "ERROR: 目标目录已存在，拒绝覆盖: package/myapp/$pkg"
        exit 1
    fi
done

# 将两个软件包放到 package/myapp 一级目录
record_imported_source "$VANTAGE_TMP" luci-theme-vantage luci-app-vantage
mv "$VANTAGE_TMP/luci-theme-vantage" ./luci-theme-vantage
mv "$VANTAGE_TMP/luci-app-vantage" ./luci-app-vantage

# 删除临时仓库
rm -rf "$VANTAGE_TMP"

echo "已添加 luci-theme-vantage、luci-app-vantage"

# Install every direct source before DIY2 resolves feed precedence.
# OpenAppFilter uses jjm2473/dev7 above; destan19 defines the same packages.
git clone --depth 1 -b main https://github.com/sbwml/luci-app-openlist2.git openlist
git clone --depth 1 https://github.com/EasyTier/luci-app-easytier.git luci-app-easytier
git clone --depth 1 https://github.com/gdy666/luci-app-lucky.git lucky
git clone --depth 1 https://github.com/sbwml/luci-app-quickfile.git quickfile
git clone --depth 1 https://github.com/eamonxg/luci-theme-shadcn.git luci-theme-shadcn
git clone --depth 1 https://github.com/jerrykuku/luci-theme-argon.git luci-theme-argon

FLUENT_TMP=.luci-theme-fluent-src
git clone --depth 1 https://github.com/LazuliKao/luci-theme-fluent.git "$FLUENT_TMP"
FLUENT_PACKAGES=()
for source in "$FLUENT_TMP"/package/*; do
    [ -d "$source" ] || continue
    destination=$(basename "$source")
    [ ! -e "$destination" ] || { echo "Duplicate direct source: $destination" >&2; exit 1; }
    FLUENT_PACKAGES+=("$destination")
    mv "$source" "$destination"
done
test "${#FLUENT_PACKAGES[@]}" -gt 0
record_imported_source "$FLUENT_TMP" "${FLUENT_PACKAGES[@]}"
rm -rf "$FLUENT_TMP"

# FUjr's feed now supplies qmodem, not the requested luci-app-modem.
# Keep the original modem UI together with its MHI and Quectel-CM recipes.
# Import only these packages; the repository also contains unrelated ROOTer trees.
MODEM_TMP=.siriling-modem-src
git clone --depth 1 -b main https://github.com/Siriling/5G-Modem-Support.git "$MODEM_TMP"
record_imported_source "$MODEM_TMP" luci-app-modem quectel_MHI quectel_cm_5G ndisc
for pkg in luci-app-modem quectel_MHI quectel_cm_5G ndisc; do
    test -f "$MODEM_TMP/$pkg/Makefile"
    [ ! -e "$pkg" ] || { echo "Duplicate modem source: $pkg" >&2; exit 1; }
    mv "$MODEM_TMP/$pkg" "$pkg"
done
rm -rf "$MODEM_TMP"
# The original modem ndisc recipe references the unavailable 1.0.2 archive.
# Retain its ndisc6/rdisc6 packages using the verified Debian upstream source.
sed -i \
    -e 's/^PKG_VERSION:=.*/PKG_VERSION:=1.0.8/' \
    -e 's|^PKG_SOURCE:=.*|PKG_SOURCE:=$(PKG_NAME)_$(PKG_VERSION).orig.tar.bz2|' \
    -e 's|^PKG_SOURCE_URL:=.*|PKG_SOURCE_URL:=https://deb.debian.org/debian/pool/main/n/ndisc6|' \
    -e 's/^PKG_MD5SUM:=.*/PKG_HASH:=1f2fb2dc1172770aa5a09d39738a44d8b753cc5e2e25e306ca78682f9fea0b4f/' \
    ndisc/Makefile

cd ../..

echo "添加插件集合源"

# iStore Packages
#echo 'src-git istore https://github.com/linkease/istore-packages.git;main' >> feeds.conf.default

# NAS Packages
echo 'src-git nas https://github.com/linkease/nas-packages.git;master' >> feeds.conf.default
echo 'src-git nas_luci https://github.com/linkease/nas-packages-luci.git;main' >> feeds.conf.default

# jjm2473 Apps
echo 'src-git jjm2473_apps https://github.com/jjm2473/openwrt-apps.git;main' >> feeds.conf.default

# Kenzok8
echo 'src-git kenzo https://github.com/kenzok8/openwrt-packages.git' >> feeds.conf.default
echo 'src-git small https://github.com/kenzok8/small.git' >> feeds.conf.default
# echo 'src-git small_package https://github.com/kenzok8/small-package.git' >> feeds.conf.default

# Kiddin9
#echo 'src-git kiddin9 https://github.com/kiddin9/op-packages.git' >> feeds.conf.default

# VIKINGYFY
# echo 'src-git vikingyfy https://github.com/VIKINGYFY/packages.git' >> feeds.conf.default

# Modem
# echo 'src-git modem https://github.com/FUjr/modem_feeds.git' >> feeds.conf.default

###############################################################################
# rtp2httpd - IPTV 流媒体转发服务
#
# 使用 stackia 官方 Feed
# 云编译通过 feeds update / feeds install 获取软件包
# 不克隆到 package/myapp
###############################################################################

echo 'src-git rtp2httpd https://github.com/stackia/rtp2httpd.git;main' >> feeds.conf.default

echo "已添加 rtp2httpd 官方 Feed:"
echo "https://github.com/stackia/rtp2httpd"

echo "package/myapp:"
find package/myapp \
    -maxdepth 1 \
    -mindepth 1 \
    -type d \
    -printf '%f\n' | sort

echo "DIY1 OK"
