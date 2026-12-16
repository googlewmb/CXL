"""Regression checks for missing input packages and final image accounting."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/s20p-config-report.py'
spec = importlib.util.spec_from_file_location('s20p_config_report', SCRIPT)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


class ConfigReportTests(unittest.TestCase):
    def run_report(self, requested, resolved, info='Package: foo\n', kconfig='', manifest=None):
        with tempfile.TemporaryDirectory(prefix='s20p-config-test-') as temporary:
            directory = Path(temporary)
            for filename, text in [('requested', requested), ('resolved', resolved),
                                   ('info', info), ('kconfig', kconfig)]:
                (directory / filename).write_text(text, encoding='utf-8')
            args = [sys.executable, str(SCRIPT), '--requested', str(directory / 'requested'),
                    '--resolved', str(directory / 'resolved'), '--package-info', str(directory / 'info'),
                    '--kconfig', str(directory / 'kconfig'), '--output', str(directory / 'report.json')]
            if manifest is not None:
                (directory / 'manifest').write_text(manifest, encoding='utf-8')
                args += ['--manifest', str(directory / 'manifest')]
            result = subprocess.run(args, capture_output=True, text=True)
            output = directory / 'report.json'
            data = json.loads(output.read_text(encoding='utf-8')) if output.exists() else None
            return result, data

    def test_selected_package_passes(self):
        result, data = self.run_report('CONFIG_PACKAGE_foo=y\n', 'CONFIG_PACKAGE_foo=y\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(data['known_packages_removed_from_image'], [])

    def test_removed_package_fails_with_diagnostics(self):
        result, data = self.run_report('CONFIG_PACKAGE_foo=y\n', '# CONFIG_PACKAGE_foo is not set\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('removed by defconfig', result.stderr)
        self.assertEqual(data['known_packages_removed_from_image'], ['foo'])

    def test_unknown_package_fails(self):
        result, data = self.run_report('CONFIG_PACKAGE_missing=y\n', '')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('unavailable in package metadata/Kconfig', result.stderr)
        self.assertEqual(data['missing_package_candidates'], ['missing'])

    def test_unknown_package_with_similar_prefix_fails(self):
        result, data = self.run_report('CONFIG_PACKAGE_foo_missing=y\n', '')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(data['missing_package_candidates'], ['foo_missing'])

    def test_known_package_suboption_is_not_reported_as_missing_package(self):
        result, data = self.run_report('CONFIG_PACKAGE_foo_INCLUDE_bar=y\n',
                                       'CONFIG_PACKAGE_foo_INCLUDE_bar=y\n',
                                       kconfig='config PACKAGE_foo_INCLUDE_bar\n  bool "Include bar"\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(data['missing_package_candidates'], [])

    def test_generated_source_and_nested_relative_source_load_suboptions(self):
        with tempfile.TemporaryDirectory(prefix='s20p-kconfig-test-') as temporary:
            root = Path(temporary)
            (root / 'tmp').mkdir()
            package = root / 'package/myapp/example'
            package.mkdir(parents=True)
            entry = root / 'tmp/.config-package.in'
            entry.write_text('source "package/myapp/example/Config.in"\n', encoding='utf-8')
            (package / 'Config.in').write_text('config PACKAGE_foo_INCLUDE_bar\n'
                                              'rsource "features.in"\n', encoding='utf-8')
            (package / 'features.in').write_text('menuconfig PACKAGE_foo_INCLUDE_baz\n', encoding='utf-8')
            self.assertEqual(report.package_kconfig_symbols(entry),
                             {'PACKAGE_foo_INCLUDE_bar', 'PACKAGE_foo_INCLUDE_baz'})

    def test_expanded_openwrt_source_path_loads_driver_options(self):
        # package-defaults.mk maps $(SOURCE) to feeds/base/... and GNU make
        # expands it in Dumpinfo/Package before package-metadata.pl emits it.
        with tempfile.TemporaryDirectory(prefix='s20p-kconfig-test-') as temporary:
            root = Path(temporary)
            (root / 'tmp').mkdir()
            driver = root / 'feeds/base/mtk/drivers/mt_wifi'
            driver.mkdir(parents=True)
            entry = root / 'tmp/.config-package.in'
            entry.write_text('source "feeds/base/mtk/drivers/mt_wifi/config.in"\n', encoding='utf-8')
            (driver / 'config.in').write_text('config PACKAGE_driver_feature\n', encoding='utf-8')
            self.assertEqual(report.package_kconfig_symbols(entry), {'PACKAGE_driver_feature'})

    def test_empty_generated_source_glob_is_allowed(self):
        with tempfile.TemporaryDirectory(prefix='s20p-kconfig-test-') as temporary:
            entry = Path(temporary) / 'kconfig'
            entry.write_text('source "package/*/image-config.in"\n', encoding='utf-8')
            self.assertEqual(report.package_kconfig_symbols(entry), set())

    def test_kconfig_source_cannot_escape_source_root(self):
        with tempfile.TemporaryDirectory(prefix='s20p-kconfig-test-') as temporary:
            root = Path(temporary)
            inside = root / 'inside'
            inside.mkdir()
            entry = inside / 'kconfig'
            entry.write_text('source "../outside.in"\n', encoding='utf-8')
            (root / 'outside.in').write_text('config PACKAGE_foo_hidden\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'leaves the OpenWrt tree'):
                report.package_kconfig_symbols(entry)

    def test_missing_explicit_kconfig_source_fails(self):
        with tempfile.TemporaryDirectory(prefix='s20p-kconfig-test-') as temporary:
            entry = Path(temporary) / 'kconfig'
            entry.write_text('source "missing.in"\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Missing Kconfig source'):
                report.package_kconfig_symbols(entry)

    def test_abi_suffix_matches_openwrt_package_naming(self):
        names = report.installed_package_names(
            'Package: libfoo\nABI-Version: 4\n\nPackage: libbar2\nABI-Version: 7\n\n'
            'Package: kmod-usb\nABI-Version: 6.6\n')
        self.assertEqual(names, {'libfoo': 'libfoo4', 'libbar2': 'libbar2-7', 'kmod-usb': 'kmod-usb'})

    def test_abi_named_manifest_package_passes(self):
        result, data = self.run_report('CONFIG_PACKAGE_libbar2=y\n', 'CONFIG_PACKAGE_libbar2=y\n',
                                       info='Package: libbar2\nABI-Version: 7\n',
                                       manifest='libbar2-7 - 1.0\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(data['manifest_checked'])

    def test_missing_manifest_package_fails(self):
        result, data = self.run_report('CONFIG_PACKAGE_libbar2=y\n', 'CONFIG_PACKAGE_libbar2=y\n',
                                       info='Package: libbar2\nABI-Version: 7\n',
                                       manifest='unrelated - 1.0\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('absent from the image manifest', result.stderr)
        self.assertEqual(data['requested_packages_missing_from_manifest'], ['libbar2'])

    def test_empty_metadata_fails(self):
        result, data = self.run_report('CONFIG_PACKAGE_foo=y\n', 'CONFIG_PACKAGE_foo=y\n', info='')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Package metadata is empty', result.stderr)
        self.assertIsNone(data)


if __name__ == '__main__':
    unittest.main()
