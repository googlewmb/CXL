#!/usr/bin/env python3
"""Account for requested config symbols instead of silently dropping them."""
import argparse
import glob
import json
import os
from pathlib import Path
import re
import shlex

def config(path):
    result = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if line.startswith('CONFIG_') and '=' in line:
            key, value = line.split('=', 1)
            result[key] = value
        elif line.startswith('# CONFIG_') and line.endswith(' is not set'):
            result[line[2:-11]] = 'n'
    return result


def installed_package_names(package_info):
    """Use OpenWrt's FormatABISuffix rule, rather than fuzzy name prefixes."""
    result = {}
    for stanza in re.split(r'(?m)^Package: ', package_info)[1:]:
        name = stanza.splitlines()[0].strip()
        abi = re.search(r'(?m)^ABI-Version: (.+)$', stanza)
        suffix = ''
        if abi and not name.startswith('kmod-'):
            suffix = ('-' if name[-1:].isdigit() else '') + abi.group(1).strip()
        result[name] = name + suffix
    return result


def package_kconfig_symbols(kconfig):
    """Follow generated Kconfig source directives within the OpenWrt tree."""
    entry = Path(kconfig).resolve()
    # OpenWrt generates tmp/.config-package.in. Keep plain test fixtures local.
    root = entry.parent.parent if entry.parent.name == 'tmp' else entry.parent
    visited = set()
    symbols = set()

    def read(path):
        path = path.resolve()
        if not path.is_relative_to(root):
            raise ValueError('Kconfig source leaves the OpenWrt tree: ' + str(path))
        if path in visited:
            return
        visited.add(path)
        text = path.read_text(encoding='utf-8')
        symbols.update(re.findall(r'^\s*(?:menu)?config\s+(PACKAGE_\S+)', text, re.M))
        for line in text.splitlines():
            if not re.match(r'^\s*(?:source|rsource|osource|orsource)\s+', line):
                continue
            fields = shlex.split(line, comments=True)
            if len(fields) != 2:
                raise ValueError('Unsupported Kconfig source directive: ' + line)
            directive, pattern = fields
            pattern = pattern.replace('$(TOPDIR)', str(root))
            pattern = pattern.replace('$' + '{TOPDIR}', str(root)).replace('$TOPDIR', str(root))
            pattern = os.path.expandvars(pattern)
            if '$' in pattern:
                raise ValueError('Unresolved variable in Kconfig source: ' + pattern)
            base = path.parent if directive in ('rsource', 'orsource') else root
            matches = sorted(glob.glob(str(base / pattern)))
            if not matches and directive in ('source', 'rsource'):
                # OpenWrt uses source globs for optional package fragments.
                if not glob.has_magic(pattern):
                    raise ValueError('Missing Kconfig source: ' + pattern)
            for child in matches:
                read(Path(child))

    read(entry)
    return symbols


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--requested', required=True)
    p.add_argument('--resolved', required=True)
    p.add_argument('--package-info', required=True)
    p.add_argument('--kconfig', help='Generated package Kconfig, used to identify package sub-options')
    p.add_argument('--manifest', help='Optional final image manifest to verify installed packages')
    p.add_argument('--output', required=True)
    args = p.parse_args()
    requested, resolved = config(args.requested), config(args.resolved)
    package_info = Path(args.package_info).read_text(encoding='utf-8')
    installed_names = installed_package_names(package_info)
    names = set(installed_names)
    if not names:
        raise SystemExit('Package metadata is empty; refusing an unverifiable configuration report')
    package_options = set()
    if args.kconfig:
        package_options = package_kconfig_symbols(args.kconfig)
    manifest_names = None
    if args.manifest:
        manifest_names = {line.split()[0] for line in
                          Path(args.manifest).read_text(encoding='utf-8').splitlines() if line.strip()}
    changes = []
    lost_packages = []
    missing_candidates = []
    missing_manifest = []
    for key, want in requested.items():
        got = resolved.get(key, 'n')
        package = key.removeprefix('CONFIG_PACKAGE_') if key.startswith('CONFIG_PACKAGE_') else None
        if package and want in ('y', 'm') and package not in names:
            # PACKAGE_* also contains application features such as
            # luci-app-passwall_INCLUDE_* and TAR_*. They are not packages.
            known_option = key.removeprefix('CONFIG_') in package_options
            # The generated Kconfig contains package sub-options too. A name
            # prefix alone must not make a deleted package or a typo valid.
            if not known_option:
                missing_candidates.append(package)
        if (manifest_names is not None and package in names and want == 'y'
                and got == 'y' and installed_names[package] not in manifest_names):
            missing_manifest.append(package)
        if want == got:
            continue
        entry = {'symbol': key, 'requested': want, 'resolved': got}
        if package in names:
            entry['package'] = package
            if (want == 'y' and got != 'y') or (want == 'm' and got not in ('y', 'm')):
                lost_packages.append(package)
        elif package:
            entry['note'] = 'Package option, virtual package, or symbol unavailable in package metadata'
        changes.append(entry)
    report = {'requested_symbols': len(requested), 'resolved_symbols': len(resolved),
              'changes': changes, 'known_packages_removed_from_image': lost_packages,
              'missing_package_candidates': sorted(missing_candidates),
              'manifest_checked': manifest_names is not None,
              'installed_package_names': {name: installed_names[name] for name in sorted(installed_names)
                                          if 'CONFIG_PACKAGE_' + name in requested},
              'requested_packages_missing_from_manifest': sorted(missing_manifest)}
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for entry in changes:
        print(entry['symbol'], entry['requested'], '->', entry['resolved'])
    if lost_packages:
        raise SystemExit('Requested packages were removed by defconfig: ' + ', '.join(lost_packages))
    if missing_manifest:
        raise SystemExit('Requested packages are absent from the image manifest: ' + ', '.join(missing_manifest))
    if missing_candidates:
        raise SystemExit('Requested package symbols are unavailable in package metadata/Kconfig: '
                         + ', '.join(sorted(missing_candidates)))
    print('All requested packages present in package metadata remain selected for the image.')

if __name__ == '__main__':
    main()
