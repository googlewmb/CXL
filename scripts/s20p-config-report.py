#!/usr/bin/env python3
"""Account for requested config symbols instead of silently dropping them."""
import argparse
import json
from pathlib import Path
import re

def config(path):
    result = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if line.startswith('CONFIG_') and '=' in line:
            key, value = line.split('=', 1)
            result[key] = value
        elif line.startswith('# CONFIG_') and line.endswith(' is not set'):
            result[line[2:-11]] = 'n'
    return result

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--requested', required=True)
    p.add_argument('--resolved', required=True)
    p.add_argument('--package-info', required=True)
    p.add_argument('--output', required=True)
    args = p.parse_args()
    requested, resolved = config(args.requested), config(args.resolved)
    package_info = Path(args.package_info).read_text(encoding='utf-8')
    names = set(re.findall(r'^Package: (.+)$', package_info, re.M))
    changes = []
    lost_packages = []
    for key, want in requested.items():
        got = resolved.get(key, 'n')
        if want == got:
            continue
        entry = {'symbol': key, 'requested': want, 'resolved': got}
        package = key.removeprefix('CONFIG_PACKAGE_') if key.startswith('CONFIG_PACKAGE_') else None
        if package in names:
            entry['package'] = package
            if want == 'y' and got != 'y':
                lost_packages.append(package)
        elif package:
            entry['note'] = 'Package option, virtual package, or symbol unavailable in package metadata'
        changes.append(entry)
    report = {'requested_symbols': len(requested), 'resolved_symbols': len(resolved),
              'changes': changes, 'known_packages_removed_from_image': lost_packages}
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for entry in changes:
        print(entry['symbol'], entry['requested'], '->', entry['resolved'])
    if lost_packages:
        raise SystemExit('Requested packages were removed by defconfig: ' + ', '.join(lost_packages))
    print('All requested packages present in package metadata remain selected for the image.')

if __name__ == '__main__':
    main()
