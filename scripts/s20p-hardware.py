#!/usr/bin/env python3
"""Compile, compare, and integrate the supplied S20P hardware evidence.

Run after target/linux/prepare. The supplied decompiled DTS supplies board
wiring; the current kernel DTS/DTSI supply current driver bindings.
"""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def command(args, cwd=None, check=True):
    result = subprocess.run([str(x) for x in args], cwd=cwd,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if check and result.returncode:
        raise RuntimeError('Command failed: ' + ' '.join(map(str, args)) + '\n' + result.stderr)
    return result


class Fdt:
    """Read the compiled tree through fdtget; do not parse DTS with grep."""
    def __init__(self, path):
        self.path = Path(path)
        self.nodes = []
        self.props = {}
        self.handles = {}
        self.values = {}
        self.walk('/')
        for node in self.nodes:
            if self.has(node, 'phandle'):
                self.handles[self.hex(node, 'phandle')[0]] = node

    def walk(self, node):
        self.nodes.append(node)
        self.props[node] = command(['fdtget', '-p', self.path, node]).stdout.splitlines()
        children = command(['fdtget', '-l', self.path, node]).stdout.splitlines()
        for child in children:
            self.walk(node.rstrip('/') + '/' + child)

    def has(self, node, prop):
        return prop in self.props.get(node, [])

    def get(self, node, prop, typ):
        key = (node, prop, typ)
        if key not in self.values:
            require(self.has(node, prop), f'{self.path.name}: missing {node}:{prop}')
            self.values[key] = command(['fdtget', '-t', typ, self.path, node, prop]).stdout.strip()
        return self.values[key]

    def string(self, node, prop):
        return self.get(node, prop, 's')

    def hex(self, node, prop):
        return [int(x, 16) for x in self.get(node, prop, 'x').split()]

    def compatible(self, value):
        matches = [n for n in self.nodes if self.has(n, 'compatible')
                   and value in self.string(n, 'compatible').split()]
        require(len(matches) == 1, f'{self.path.name}: expected one compatible={value}, found {matches}')
        return matches[0]

    def named(self, prop, value):
        matches = [n for n in self.nodes if self.has(n, prop) and self.string(n, prop) == value]
        require(len(matches) == 1, f'{self.path.name}: expected one {prop}={value}, found {matches}')
        return matches[0]

    def children(self, parent):
        return [n for n in self.nodes if n.rsplit('/', 1)[0] == parent.rstrip('/') and n != '/']

    def ref(self, node, prop):
        value = self.hex(node, prop)
        require(value and value[0] in self.handles, f'Unresolved phandle: {node}:{prop}')
        return self.handles[value[0]], value[1:]

    def gpio(self, node, prop='gpios'):
        controller, cells = self.ref(node, prop)
        require('pinctrl@1001f000' in controller, f'Unexpected GPIO controller: {controller}')
        require(len(cells) == 2, f'Unexpected GPIO cells: {node}:{prop}={cells}')
        return cells


def board(tree):
    data = {'model': tree.string('/', 'model'),
            'board_compatible': tree.string('/', 'compatible').split()[0]}
    memories = [n for n in tree.children('/') if n.rsplit('/', 1)[-1].split('@')[0] == 'memory']
    require(len(memories) == 1, 'Expected exactly one board memory node')
    memory = memories[0]
    data['memory_reg'] = tree.hex(memory, 'reg')
    data['memory_device_type'] = tree.string(memory, 'device_type') if tree.has(memory, 'device_type') else None
    mmc = tree.compatible('mediatek,mt7986-mmc')
    data['emmc'] = {p: tree.hex(mmc, p) for p in ['bus-width', 'max-frequency', 'hs400-ds-delay']}
    data['emmc'].update({p: tree.has(mmc, p) for p in
                        ['non-removable', 'no-sd', 'no-sdio', 'mmc-hs200-1_8v', 'mmc-hs400-1_8v']})
    data['emmc']['status'] = tree.string(mmc, 'status')
    factory = tree.named('partname', 'factory')
    layout = factory + '/nvmem-layout'
    data['factory_cells'] = {n.rsplit('/', 1)[-1]: tree.hex(n, 'reg') for n in tree.children(layout)}
    eth = tree.compatible('mediatek,mt7986-eth')
    for idx in [0, 1]:
        mac = f'{eth}/mac@{idx}'
        target, index = tree.ref(mac, 'nvmem-cells')
        data[f'gmac{idx}'] = {'phy_mode': tree.string(mac, 'phy-mode'),
                            'mac_cell_reg': tree.hex(target, 'reg'), 'mac_cell_index': index}
    data['gmac0']['fixed_speed'] = tree.hex(eth + '/mac@0/fixed-link', 'speed')
    phy, _ = tree.ref(eth + '/mac@1', 'phy-handle')
    data['gmac1']['phy_reg'] = tree.hex(phy, 'reg')
    switch = tree.compatible('mediatek,mt7531')
    data['switch'] = {'reg': tree.hex(switch, 'reg'), 'reset_gpio': tree.gpio(switch, 'reset-gpios')}
    ports = switch + '/ports'
    data['switch']['ports'] = {str(tree.hex(n, 'reg')[0]): tree.string(n, 'label') for n in tree.children(ports)}
    cpu_port = ports + '/port@6'
    cpu_mac, _ = tree.ref(cpu_port, 'ethernet')
    require(cpu_mac == eth + '/mac@0', 'Switch CPU port must connect to GMAC0')
    data['switch']['cpu_mode'] = tree.string(cpu_port, 'phy-mode')
    data['switch']['cpu_speed'] = tree.hex(cpu_port + '/fixed-link', 'speed')
    lan6 = ports + '/port@5'
    lan6_phy, _ = tree.ref(lan6, 'phy-handle')
    data['switch']['lan6_phy'] = tree.hex(lan6_phy, 'reg')
    data['switch']['lan6_mode'] = tree.string(lan6, 'phy-mode')
    for idx in [5, 7]:
        matches = [n for n in tree.children(eth + '/mdio-bus') if n.endswith(f'ethernet-phy@{idx}')]
        require(len(matches) == 1, f'Missing PHY{idx}')
        phy = matches[0]
        data[f'phy{idx}'] = {'reg': tree.hex(phy, 'reg'), 'reset_gpio': tree.gpio(phy, 'reset-gpios'),
                           'interrupts': tree.hex(phy, 'interrupts'),
                           'reset_assert_us': tree.hex(phy, 'reset-assert-us'),
                           'reset_deassert_us': tree.hex(phy, 'reset-deassert-us')}
    keys = tree.compatible('gpio-keys')
    buttons = tree.children(keys)
    require(len(buttons) == 1, 'Expected one reset button')
    data['reset'] = {'gpio': tree.gpio(buttons[0]), 'linux_code': tree.hex(buttons[0], 'linux,code')}
    leds = tree.compatible('gpio-leds')
    data['led_gpios'] = sorted(tree.gpio(n) for n in tree.children(leds))
    usb = tree.named('regulator-name', 'usb_vbus')
    data['usb_vbus_gpio'] = tree.gpio(usb)
    data['stdout'] = tree.string('/chosen', 'stdout-path')
    data['bootargs_append'] = tree.string('/chosen', 'bootargs-append')
    return data


def validate(data, usb, label):
    expected = {'model': 'S20P AX6000', 'board_compatible': 'clx,s20p',
                'memory_reg': [0, 0x40000000, 0, 0x80000000],
                'factory_cells': {'eeprom@0': [0, 4096], 'macaddr@24': [36, 6], 'macaddr@2a': [42, 6]},
                'gmac0': {'phy_mode': '2500base-x', 'mac_cell_reg': [42, 6], 'mac_cell_index': [0], 'fixed_speed': [2500]},
                'gmac1': {'phy_mode': '2500base-x', 'mac_cell_reg': [36, 6], 'mac_cell_index': [0], 'phy_reg': [7]},
                'switch': {'reg': [31], 'reset_gpio': [5, 0],
                           'ports': {'0': 'lan5', '1': 'lan4', '2': 'lan3', '3': 'lan2', '4': 'lan1', '5': 'lan6', '6': 'cpu'},
                           'cpu_mode': '2500base-x', 'cpu_speed': [2500], 'lan6_phy': [5], 'lan6_mode': '2500base-x'},
                'reset': {'gpio': [16, 1], 'linux_code': [408]},
                'led_gpios': [[1, 1], [2, 1], [22, 1]], 'usb_vbus_gpio': [usb, 0],
                'stdout': 'serial0:115200n8',
                'emmc': {'bus-width': [8], 'max-frequency': [200000000], 'hs400-ds-delay': [0x14014],
                         'non-removable': True, 'no-sd': True, 'no-sdio': True,
                         'mmc-hs200-1_8v': True, 'mmc-hs400-1_8v': True, 'status': 'okay'}}
    for idx, gpio, irq in [(5, 48, 47), (7, 6, 46)]:
        expected[f'phy{idx}'] = {'reg': [idx], 'reset_gpio': [gpio, 1], 'interrupts': [irq, 8],
                               'reset_assert_us': [100000], 'reset_deassert_us': [100000]}
    for key, value in expected.items():
        require(data.get(key) == value, f'{label}: {key}: expected {value!r}, found {data.get(key)!r}')


def validate_hnat(tree):
    nodes = [n for n in tree.nodes if tree.has(n, 'mtketh-wan')]
    require(len(nodes) == 1, 'Current proprietary HNAT node must be retained')
    values = {p: tree.string(nodes[0], p) for p in
              ['mtketh-wan', 'mtketh-lan', 'mtketh-lan2', 'mtketh-ppd', 'status']}
    require(values == {'mtketh-wan': 'eth1', 'mtketh-lan': 'lan', 'mtketh-lan2': 'none',
                       'mtketh-ppd': 'eth0', 'status': 'okay'},
            'HNAT topology must match six DSA LAN ports and GMAC1 WAN')
    return values


def compile_tree(dts, output, kernel=None):
    compile_input = dts
    if kernel is not None:
        compile_input = output.with_suffix('.preprocessed.dts')
        includes = [dts.parent, kernel / 'arch/arm64/boot/dts/mediatek',
                    kernel / 'arch/arm64/boot/dts', kernel / 'include',
                    kernel / 'scripts/dtc/include-prefixes']
        cpp = shutil.which('cpp') or shutil.which('gcc')
        require(cpp, 'Install gcc/cpp for kernel DTS preprocessing')
        result = command([cpp, '-E', '-nostdinc', '-undef', '-D__DTS__', '-x', 'assembler-with-cpp',
                          *[item for directory in includes for item in ['-I', directory]], dts])
        compile_input.write_text(result.stdout, encoding='utf-8')
        output.with_suffix('.cpp.log').write_text(result.stderr, encoding='utf-8')
    result = command(['dtc', '-I', 'dts', '-O', 'dtb', '-o', output, compile_input], check=False)
    output.with_suffix('.dtc.log').write_text(result.stderr, encoding='utf-8')
    require(result.returncode == 0, f'DTC rejected {dts}: {result.stderr}')
    return Fdt(output)


def shell_board_case(text, selector, label):
    """Read one board case arm, including its nested cases."""
    lines = text.splitlines()
    pattern = re.compile(r'^\s*' + re.escape(selector) + r'\s*(?:\)|\|)')
    starts = [idx for idx, line in enumerate(lines) if pattern.match(line)]
    require(len(starts) == 1, f'{label}: expected one {selector} board case, found {len(starts)}')
    start = starts[0]
    close = next((idx for idx in range(start, len(lines)) if lines[idx].rstrip().endswith(')')), None)
    require(close is not None, f'{label}: unterminated {selector} case selector')
    first = next((idx for idx in range(close + 1, len(lines))
                  if lines[idx].strip() and not lines[idx].lstrip().startswith('#')), None)
    require(first is not None, f'{label}: empty {selector} case body')
    indent = re.match(r'^[ \t]*', lines[first]).group()
    end = next((idx for idx in range(first, len(lines))
                if re.fullmatch(re.escape(indent) + r';;\s*', lines[idx])), None)
    require(end is not None, f'{label}: unterminated {selector} case body')
    return '\n'.join(lines[close + 1:end])


def legacy_patch_report(project, source, output, integrated):
    patch = project / 'padavanonly-24.10/CLX-S20P/fix.patch'
    check = command(['git', 'apply', '--check', patch], cwd=source, check=False)
    (output / 'legacy-fix-patch-check.log').write_text(check.stdout + check.stderr, encoding='utf-8')
    shutil.copyfile(patch, output / 'supplied-fix.patch')
    preinit = (source / 'target/linux/mediatek/filogic/base-files/lib/preinit/90_extract_caldata').read_text()
    env = (source / 'package/boot/uboot-envtools/files/mediatek_filogic').read_text()
    network = (source / 'target/linux/mediatek/filogic/base-files/etc/board.d/02_network').read_text()
    env_case = shell_board_case(env, 'clx,s20p', 'U-Boot environment')
    network_case = shell_board_case(network, 'clx,s20p', 'Network interfaces')
    caldata_case = shell_board_case(preinit, 'clx,s20p*', 'Calibration extraction')
    require('ubootenv_add_mmc_default' in env_case and 'export_fitblk_bootdev' in env_case,
            'Missing native S20P FIT/eMMC U-Boot environment support')
    require(re.search(r'ucidef_set_interfaces_lan_wan\s+"lan1 lan2 lan3 lan4 lan5 lan6"\s+"?eth1"?(?:\s|$)', network_case),
            'S20P case must configure all six LAN ports and GMAC1 WAN')
    require('FIRMWARE=MT7986_iPAiLNA_EEPROM_AX6000.bin' in caldata_case,
            'Missing native S20P calibration dispatch')
    require('s20p_prepare_caldata' in caldata_case,
            'S20P case must call the MAC-preserving calibration helper')
    helper = source / 'files/lib/functions/s20p-caldata.sh'
    require(helper.is_file(), 'Install the MAC-preserving S20P EEPROM helper before hardware integration')
    helper_text = helper.read_text()
    require('for off in 4 36 42' in helper_text, 'EEPROM helper must preserve Wi-Fi, WAN and LAN identity fields')
    require(integrated['gmac0']['mac_cell_reg'] == [42, 6] and integrated['gmac1']['mac_cell_reg'] == [36, 6], 'Native Ethernet MAC sources differ from legacy patch')
    return {'sha256': sha(patch), 'git_apply_check_exit_code': check.returncode, 'literal_patch_applied': False,
            'reason': 'Supplied patch targets old supergateway,s20p and jdcloud cases. Current board identity is clx,s20p. It is evaluated as input, not applied to unrelated boards.',
            'intent_mapping': {
                'uboot_env': 'Current clx,s20p native FIT/eMMC dispatch uses ubootenv_add_mmc_default. The old direct-MMC hunk is superseded; no old hunk is claimed applied.',
                'ethernet_macs': 'Compiled current DTS reads LAN factory+0x2a and WAN factory+0x24, equivalent to the legacy shell assignments.',
                'wifi_identity': 'The BIN EEPROM helper preserves factory+0x04 directly, replacing the need to inject the same base MAC through legacy ra0/rax0 DAT overrides. Driver determines the secondary BSS identity; live-device verification remains required.',
                'calibration': 'Current clx,s20p* preinit dispatch selects MT7986_iPAiLNA_EEPROM_AX6000.bin and the MAC-preserving helper, superseding old supergateway,s20p extraction.',
                'unrelated_devices': 'No jdcloud or supergateway cases changed.'}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', required=True, type=Path)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--usb-gpio', choices=[17, 24], default=24, type=int)
    parser.add_argument('--verify-final', action='store_true',
                        help='Validate the compiled image DTB without changing any source inputs')
    args = parser.parse_args()
    project, source, output = args.project.resolve(), args.source.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    for tool in (['fdtget'] if args.verify_final else ['dtc', 'fdtget', 'git']):
        require(shutil.which(tool), f'Required command unavailable: {tool}')
    if args.verify_final:
        candidates = sorted(p for p in source.glob(
            'build_dir/target-*/linux-mediatek_filogic/image-mt7986a-clx-s20p.dtb') if p.is_file())
        require(len(candidates) == 1, f'Expected one final S20P image DTB, found {candidates}')
        final = candidates[0]
        tree = Fdt(final)
        topology = board(tree)
        validate(topology, args.usb_gpio, 'Final firmware image DTB')
        require(topology['memory_device_type'] == 'memory', 'Final DTB must retain memory device_type')
        acceleration = validate_hnat(tree)
        record = {'status': 'passed', 'dtb': str(final.relative_to(source)),
                  'dtb_sha256': sha(final), 'usb_gpio_selected': args.usb_gpio,
                  'compiled_image_topology': topology, 'retained_hnat': acceleration,
                  'scope': 'Validates the DTB used by OpenWrt image generation; physical hardware tests remain required.'}
        (output / 'final-image-dtb.json').write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        shutil.copyfile(final, output / 'final-image-mt7986a-clx-s20p.dtb')
        print(f'Final image DTB topology validated; USB VBUS GPIO{args.usb_gpio}; SHA256={sha(final)}')
        return
    user_dts = project / 'padavanonly-24.10/clx_s20p_device_tree.dts'
    source_dts = source / 'target/linux/mediatek/dts-ext/mt7986a-clx-s20p.dts'
    require(user_dts.is_file() and source_dts.is_file(), 'Missing supplied or current S20P DTS')
    kernels = sorted(p for p in source.glob('build_dir/target-*/linux-mediatek_filogic/linux-*')
                     if (p / 'arch/arm64/boot/dts/mediatek/mt7986a.dtsi').is_file())
    require(len(kernels) == 1, f'Expected one prepared Filogic kernel; run target/linux/prepare first: {kernels}')
    kernel = kernels[0]
    shutil.copyfile(user_dts, output / 'supplied-clx_s20p_device_tree.dts')
    original = source_dts.read_text(encoding='utf-8')
    (output / 'source-before.dts').write_text(original, encoding='utf-8')
    user_tree = compile_tree(user_dts, output / 'supplied.dtb')
    user = board(user_tree)
    validate(user, 24, 'Supplied board evidence')
    before_tree = compile_tree(source_dts, output / 'source-before.dtb', kernel)
    before = board(before_tree)
    validate(before, before['usb_vbus_gpio'][0], 'Current kernel board')
    require(before['usb_vbus_gpio'][0] in [17, 24], 'Unexpected current USB GPIO')
    pattern = r'(usb_vbus:\s*regulator-usb-vbus\s*\{[^}]*?\bgpios\s*=\s*<\s*&pio\s+)(?:17|24|0x11|0x18)(\s+GPIO_ACTIVE_HIGH\s*>;)'
    modified, count = re.subn(pattern, lambda m: m.group(1) + str(args.usb_gpio) + m.group(2), original, flags=re.S)
    require(count == 1, 'Expected one current USB VBUS GPIO assignment')
    patch_text = ''.join(difflib.unified_diff(original.splitlines(True), modified.splitlines(True),
                         fromfile='a/target/linux/mediatek/dts-ext/mt7986a-clx-s20p.dts',
                         tofile='b/target/linux/mediatek/dts-ext/mt7986a-clx-s20p.dts'))
    (output / 's20p-usb-vbus.patch').write_text(patch_text, encoding='utf-8')
    source_dts.write_text(modified, encoding='utf-8', newline='\n')
    synchronized = []
    for prepared in kernel.rglob('mt7986a-clx-s20p.dts'):
        if prepared.is_file():
            prepared.write_text(modified, encoding='utf-8', newline='\n')
            synchronized.append(str(prepared.relative_to(source)))
    integrated_tree = compile_tree(source_dts, output / 'source-integrated.dtb', kernel)
    integrated = board(integrated_tree)
    validate(integrated, args.usb_gpio, 'Integrated current kernel board')
    require(integrated['memory_device_type'] == 'memory', 'Preserve current kernel memory device_type')
    hnat_values = validate_hnat(integrated_tree)
    patch_report = legacy_patch_report(project, source, output, integrated)
    report = {'status': 'passed', 'tools': {t: command([t, '--version'], check=False).stdout.strip() for t in ['dtc', 'fdtget']},
              'prepared_kernel': str(kernel.relative_to(source)), 'input_dts_sha256': sha(user_dts),
              'integrated_dts_sha256': sha(source_dts), 'usb_gpio_selected': args.usb_gpio,
              'usb_gpio_authority': (f'Project-supplied DTS specifies GPIO{user["usb_vbus_gpio"][0]}; '
                                     f'current source specifies GPIO{before["usb_vbus_gpio"][0]}. '
                                     f'Build selects GPIO{args.usb_gpio}; physical USB power operation has not been verified.'),
              'prepared_dts_copies_synchronized': synchronized, 'supplied': user, 'upstream_before': before,
              'integrated': integrated, 'retained_hnat': hnat_values, 'legacy_fix_patch': patch_report,
              'binding_differences_retained': [
                  'Supplied decompiled memory node lacks device_type; keep current kernel memory device_type=memory.',
                  'Keep current kernel DTSI, clock/interrupt bindings, MMC address cells and HNAT/WARP nodes.',
                  'Current kernel LED function/color names replace old label names; GPIO wiring is identical.',
                  'Current kernel root PARTLABEL boot argument retained; old appended rootfstype list omitted.',
                  'Supplied original DTS and legacy fix.patch are archived with checksums and used as integration/validation inputs.'],
              'remaining_validation': ['Compiled topology does not verify physical boot, Wi-Fi RF calibration, throughput, thermals or USB power operation on hardware.']}
    (output / 'hardware-comparison.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    record_dir = source / 'files/usr/share/s20p'
    record_dir.mkdir(parents=True, exist_ok=True)
    record = {k: report[k] for k in ['input_dts_sha256', 'integrated_dts_sha256', 'usb_gpio_selected', 'usb_gpio_authority']}
    record['legacy_fix_patch_sha256'] = patch_report['sha256']
    record['legacy_literal_patch_applied'] = False
    (record_dir / 'hardware-inputs.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Compiled supplied/current DTS, validated topology, integrated USB VBUS GPIO{args.usb_gpio}; report: {output / "hardware-comparison.json"}')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('S20P HARDWARE VALIDATION FAILED:', error, file=sys.stderr)
        sys.exit(1)
