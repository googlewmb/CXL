#!/usr/bin/env python3
"""Exercise the generated preinit helper with temporary factory images."""
import argparse
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True)
    parser.add_argument('--shell', default='/bin/sh',
                        help='POSIX shell used to exercise the generated helper')
    parser.add_argument('--busybox', help='Optional BusyBox binary (runs its sh applet)')
    args = parser.parse_args()
    source = Path(args.source)
    name = 'MT7986_iPAiLNA_EEPROM_AX6000.bin'
    template = (source / 'files/usr/share/s20p' / name).read_bytes()
    helper = (source / 'files/lib/functions/s20p-caldata.sh').read_text()
    assert len(template) == 4096
    factory = bytearray(template)
    for offset, mac in [(4, '02aabbccdd01'), (36, '02aabbccdd02'), (42, '02aabbccdd03')]:
        factory[offset:offset+6] = bytes.fromhex(mac)
    cases = [
        ('preserve-device-identity', bytes(factory), template, 'high-power'),
        ('corrupt-template-falls-back', bytes(factory), bytes([template[0] ^ 1]) + template[1:], 'stock'),
        ('multicast-mac-falls-back', bytes(factory[:4]) + b'\x01' + bytes(factory[5:]), template, 'stock'),
        ('invalid-wan-mac-falls-back', bytes(factory[:36]) + bytes(6) + bytes(factory[42:]), template, 'stock'),
        ('invalid-lan-mac-falls-back', bytes(factory[:42]) + bytes([255]) * 6 + bytes(factory[48:]), template, 'stock'),
        ('short-factory-refused', bytes(factory[:100]), template, None),
        ('wrong-chip-refused', b'\x00\x00' + bytes(factory[2:]), template, None),
    ]
    for label, original, tpl, expected_mode in cases:
        with tempfile.TemporaryDirectory(prefix='s20p-eeprom-test-') as temporary:
            root = Path(temporary)
            tpl_path = root / name
            tpl_path.write_bytes(tpl)
            factory_path = root / 'factory.bin'
            factory_path.write_bytes(original)
            before = hashlib.sha256(original).hexdigest()
            if os.name != 'nt':
                factory_path.chmod(0o444)
            isolated = helper.replace('/usr/share/s20p/' + name, tpl_path.as_posix())
            isolated = isolated.replace('/lib/firmware', (root / 'firmware').as_posix())
            isolated = isolated.replace('/tmp/s20p-eeprom-status', (root / 'status').as_posix())
            script = root / 'helper.sh'
            script.write_text(isolated)
            command = 'find_mmc_part() { printf "%s\\n" ' + shlex.quote(str(factory_path)) + '; }; '
            command += 'FIRMWARE=' + shlex.quote(name) + '; . ' + shlex.quote(str(script)) + '; s20p_prepare_caldata'
            shell = [str(Path(args.busybox).resolve()), 'sh'] if args.busybox else [args.shell]
            run = subprocess.run(shell + ['-c', command], capture_output=True, text=True)
            assert hashlib.sha256(factory_path.read_bytes()).hexdigest() == before, (label, 'factory changed')
            result = root / 'firmware' / name
            if expected_mode is None:
                assert run.returncode != 0 and not result.exists(), (label, run.stdout, run.stderr)
            else:
                assert run.returncode == 0, (label, run.stdout, run.stderr)
                assert (root / 'status').read_text().strip() == expected_mode
                actual = result.read_bytes()
                assert len(actual) == 4096
                if expected_mode == 'stock':
                    assert actual == original
                else:
                    expected = bytearray(template)
                    for offset in [4, 36, 42]:
                        expected[offset:offset+6] = original[offset:offset+6]
                    assert actual == bytes(expected), label
            print('PASS:', label)

if __name__ == '__main__':
    main()
