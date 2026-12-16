#!/usr/bin/env python3
"""Install the checked project calibration in BIN mode without writing factory."""
import argparse
import hashlib
import json
from pathlib import Path
import re


EXPECTED_SHA256 = '8c427ab6bf78d5301c50c083ca8757969f11a7a3087848c4e0cc1b3d4f714c38'
NAME = 'MT7986_iPAiLNA_EEPROM_AX6000.bin'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--eeprom', type=Path, required=True)
    args = parser.parse_args()
    source = args.source.resolve()
    data = args.eeprom.read_bytes()
    require(len(data) == 2097152, 'Wrong project EEPROM size; expected 2 MiB')
    require(hashlib.sha256(data).hexdigest() == EXPECTED_SHA256, 'Project EEPROM SHA256 differs')
    require(data[:2] == bytes.fromhex('8679'), 'Wrong MT7986 calibration chip ID')
    preinit = source / 'target/linux/mediatek/filogic/base-files/lib/preinit/90_extract_caldata'
    kconfig = (source / 'package/mtk/drivers/mt_wifi/config.in').read_text(encoding='utf-8')
    for symbol in ['MTK_MT_WIFI_DRIVER_VERSION_7673', 'MTK_MT_WIFI_MT7986_20260601',
                   'MTK_FIRST_IF_IPAILNA', 'MTK_WIFI_SKU_TYPE', 'MTK_WIFI_ADIE_TYPE']:
        require(re.search(r'(?m)^\s*config\s+' + symbol + r'\s*$', kconfig), 'Missing Kconfig: ' + symbol)
    config_path = source / '.config'
    require(config_path.is_file(), 'Load project config.buildinfo before EEPROM integration')
    settings = {
        'CONFIG_PACKAGE_kmod-mt_wifi': 'y',
        'CONFIG_MTK_MT_WIFI_DRIVER_VERSION_7673': 'y',
        'CONFIG_MTK_MT_WIFI_MT7986_20260601': 'y',
        'CONFIG_MTK_MT_WIFI_FIRMWARE_PATH_MT7986': '"mt7986-fw-20260601"',
        'CONFIG_MTK_FIRST_IF_IPAILNA': 'y',
        'CONFIG_MTK_WIFI_ADIE_TYPE': '"mt7975"',
        'CONFIG_MTK_WIFI_SKU_TYPE': '"AX6000"',
        'CONFIG_BUSYBOX_CONFIG_SHA256SUM': 'y',
    }
    remove = set(settings) | {'CONFIG_MTK_MT7986_NEW_FW', 'CONFIG_MTK_WIFI_DRIVER_VERSION_7673',
                              'CONFIG_MTK_MT_WIFI_DRIVER_VERSION_7661', 'CONFIG_MTK_MT_WIFI_DRIVER_VERSION_7672'}
    config_lines = [line for line in config_path.read_text(encoding='utf-8').splitlines()
                    if not any(line.startswith(key + '=') or line == '# ' + key + ' is not set'
                               for key in remove)]
    config_lines.extend(key + '=' + value for key, value in settings.items())
    profiles = source / 'package/mtk/drivers/wifi-profile/files/mt7986'
    for band in [0, 1]:
        profile = profiles / f'mt7986-ax6000.dbdc.b{band}.dat'
        require(re.search(r'(?m)^E2pAccessMode=4\s*$', profile.read_text(encoding='utf-8')),
                'Expected driver BIN mode in ' + str(profile))
    require(re.search(r'(?m)^INDEX0_EEPROM_offset=0x0\s*$',
                      (profiles / 'l1profile.dat').read_text(encoding='utf-8')), 'Unexpected EEPROM offset')
    require('e2p_type != E2P_BIN_MODE' in (source / 'package/mtk/drivers/mt_wifi/patches-7673/040-allow-rbus-bin-eeprom-mode.patch').read_text(encoding='utf-8'),
            'Required RBUS BIN-mode support patch is missing')
    replacement = '''\tclx,s20p*)
\t\tFIRMWARE=MT7986_iPAiLNA_EEPROM_AX6000.bin
\t\t. /lib/functions/s20p-caldata.sh
\t\ts20p_prepare_caldata
\t\t;;'''
    preinit_text, count = re.subn(r'\tclx,s20p\*\).*?\n\t\t;;', lambda _: replacement,
                                  preinit.read_text(encoding='utf-8'), flags=re.S)
    require(count == 1, 'Expected exactly one clx,s20p calibration dispatch')
    calibration = data[:4096]
    calibration_hash = hashlib.sha256(calibration).hexdigest()
    helper = r'''# Factory is opened read-only; output is staged under /lib/firmware.
s20p_prepare_caldata() (
    template=/usr/share/s20p/MT7986_iPAiLNA_EEPROM_AX6000.bin
    expected=@CALIBRATION_SHA256@
    target="/lib/firmware/$FIRMWARE"
    part=$(find_mmc_part factory)
    [ -n "$part" ] && [ -r "$part" ] || {
        echo 's20p-eeprom: factory unavailable; calibration not installed' >&2
        return 1
    }
    mkdir -p /lib/firmware || return 1
    stage=$(mktemp -d /lib/firmware/.s20p-eeprom.XXXXXX) || return 1
    trap 'rm -f "$stage/factory.bin" "$stage/firmware.bin"; rmdir "$stage"' EXIT
    dd if="$part" of="$stage/factory.bin" bs=4096 count=1 2>/dev/null || return 1
    [ "$(wc -c < "$stage/factory.bin")" -eq 4096 ] || return 1
    [ "$(hexdump -v -n 2 -e '1/1 "%02x"' "$stage/factory.bin")" = 8679 ] || {
        echo 's20p-eeprom: factory chip ID invalid; calibration not installed' >&2
        return 1
    }
    mode=stock
    valid=true
    for off in 4 36 42; do
        mac=$(hexdump -v -s "$off" -n 6 -e '1/1 "%02x"' "$stage/factory.bin")
        first=$(hexdump -v -s "$off" -n 1 -e '1/1 "%u"' "$stage/factory.bin")
        if [ "$(printf %s "$mac" | wc -c)" -ne 12 ] || [ "$mac" = 000000000000 ] || [ "$mac" = ffffffffffff ] || [ $((first & 1)) -ne 0 ]; then
            valid=false
        fi
    done
    if [ "$valid" = true ] && [ -r "$template" ] && [ "$(wc -c < "$template")" -eq 4096 ]; then
        actual=$(sha256sum "$template" 2>/dev/null | cut -d ' ' -f 1)
        if [ "$actual" = "$expected" ] && cp "$template" "$stage/firmware.bin"; then
            mode=high-power
            for off in 4 36 42; do
                dd if="$stage/factory.bin" of="$stage/firmware.bin" bs=1 skip="$off" seek="$off" count=6 conv=notrunc 2>/dev/null || mode=stock
                [ "$(hexdump -v -s "$off" -n 6 -e '1/1 "%02x"' "$stage/factory.bin")" = "$(hexdump -v -s "$off" -n 6 -e '1/1 "%02x"' "$stage/firmware.bin")" ] || mode=stock
            done
            [ "$(wc -c < "$stage/firmware.bin")" -eq 4096 ] || mode=stock
        fi
    fi
    if [ "$mode" != high-power ]; then
        cp "$stage/factory.bin" "$stage/firmware.bin" || return 1
        echo 's20p-eeprom: using original factory calibration' >&2
    fi
    chmod 0644 "$stage/firmware.bin" || return 1
    mv -f "$stage/firmware.bin" "$target" || return 1
    printf '%s\n' "$mode" > /tmp/s20p-eeprom-status
    echo "s20p-eeprom: $mode installed; device MACs preserved" >&2
)
'''.replace('@CALIBRATION_SHA256@', calibration_hash)
    destination = source / 'files/usr/share/s20p'
    destination.mkdir(parents=True, exist_ok=True)
    (destination / NAME).write_bytes(calibration)
    helper_path = source / 'files/lib/functions/s20p-caldata.sh'
    helper_path.parent.mkdir(parents=True, exist_ok=True)
    helper_path.write_text(helper, encoding='utf-8', newline='\n')
    preinit.write_text(preinit_text, encoding='utf-8', newline='\n')
    config_path.write_text('\n'.join(config_lines) + '\n', encoding='utf-8', newline='\n')
    record = {'input_name': NAME, 'input_size': len(data), 'input_sha256': EXPECTED_SHA256,
              'calibration_size': len(calibration), 'calibration_sha256': calibration_hash,
              'mac_offsets_preserved': [4, 36, 42], 'factory_write': False, 'driver_mode': 'BIN'}
    (destination / 'eeprom-input.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    print('Installed checked 4 KiB project calibration, BIN mode, MAC preservation and factory fallback.')


if __name__ == '__main__':
    main()
