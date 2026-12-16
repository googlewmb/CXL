"""Regression cases for DIY2 recipe selection; no network or OpenWrt checkout."""
import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'padavanonly-24.10/CLX-S20P/diy-part2.sh'
SCANNER = SCRIPT.read_text(encoding='utf-8').split(
    "<<'PY_DIRECT_PACKAGES'\n", 1)[1].split('\nPY_DIRECT_PACKAGES', 1)[0]


def recipe(*names):
    return 'include $(TOPDIR)/rules.mk\n' + ''.join(
        f'define Package/{name}\nendef\n' for name in names)


class RecipeSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        previous = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, previous)

    def write_recipe(self, relative, text):
        destination = self.root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding='utf-8')
        return destination

    def feed_link(self):
        entry = self.root / 'package/feeds/packages/smartdns'
        entry.parent.mkdir(parents=True, exist_ok=True)
        try:
            entry.symlink_to(self.root / 'feeds/packages/smartdns', target_is_directory=True)
        except OSError as error:
            self.skipTest(f'This host cannot create directory symlinks: {error}')
        return entry

    def scan(self):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            exec(compile(SCANNER, str(SCRIPT), 'exec'), {})
        return set(output.getvalue().splitlines())

    def test_smartdns_overlap_retains_core_and_ui(self):
        # Both upstream recipes define smartdns and smartdns-ui. The collection
        # directory sorts before smartdns unless the explicit priority is used.
        upstream = self.write_recipe('package/myapp/smartdns/Makefile',
                                     recipe('smartdns', 'smartdns-ui'))
        collection = self.write_recipe('package/myapp/passwall-packages/smartdns/Makefile',
                                       recipe('smartdns', 'smartdns-ui'))
        self.assertEqual(self.scan(), {'smartdns', 'smartdns-ui'})
        self.assertTrue(upstream.is_file())
        self.assertFalse(collection.parent.exists())

    def test_conflicting_individual_sources_are_rejected(self):
        first = self.write_recipe('package/myapp/smartdns/Makefile', recipe('smartdns'))
        second = self.write_recipe('package/myapp/other/Makefile', recipe('smartdns'))
        with self.assertRaisesRegex(SystemExit, 'Duplicate individual upstream recipes'):
            self.scan()
        self.assertTrue(first.is_file())
        self.assertTrue(second.is_file())

    def test_collection_with_unique_sibling_is_preserved(self):
        self.write_recipe('package/myapp/smartdns/Makefile', recipe('smartdns'))
        collection = self.write_recipe('package/myapp/passwall-packages/smartdns/Makefile',
                                       recipe('smartdns', 'smartdns-ui'))
        with self.assertRaisesRegex(SystemExit, 'unique packages.*smartdns-ui'):
            self.scan()
        self.assertTrue(collection.is_file())

    def test_redundant_feed_link_is_removed(self):
        self.write_recipe('package/myapp/smartdns/Makefile', recipe('smartdns'))
        source = self.write_recipe('feeds/packages/smartdns/Makefile', recipe('smartdns'))
        entry = self.feed_link()
        self.assertEqual(self.scan(), {'smartdns'})
        self.assertFalse(entry.is_symlink())
        self.assertTrue(source.is_file())

    def test_feed_with_unique_sibling_is_preserved(self):
        self.write_recipe('package/myapp/smartdns/Makefile', recipe('smartdns'))
        self.write_recipe('feeds/packages/smartdns/Makefile', recipe('smartdns', 'smartdns-ui'))
        entry = self.feed_link()
        with self.assertRaisesRegex(SystemExit, 'unique packages.*smartdns-ui'):
            self.scan()
        self.assertTrue(entry.is_symlink())

    def test_distinct_collection_luci_and_kernel_recipes_are_retained(self):
        self.write_recipe('package/myapp/smartdns/Makefile', recipe('smartdns'))
        collection = self.write_recipe('package/myapp/passwall-packages/xray/Makefile',
                                       recipe('xray-core'))
        self.write_recipe('package/myapp/ui/Makefile',
                          'include $(TOPDIR)/rules.mk\nPKG_NAME:=luci-app-smartdns\nLUCI_TITLE:=SmartDNS\n')
        self.write_recipe('package/myapp/quectel_MHI/Makefile',
                          'include $(TOPDIR)/rules.mk\ndefine KernelPackage/pcie_mhi\nendef\n')
        # Nested source Makefiles do not describe OpenWrt packages.
        self.write_recipe('package/myapp/quectel_MHI/src/Makefile',
                          'define Package/smartdns\nendef\n')
        self.assertEqual(self.scan(),
                         {'smartdns', 'xray-core', 'luci-app-smartdns', 'kmod-pcie_mhi'})
        self.assertTrue(collection.is_file())


if __name__ == '__main__':
    unittest.main()
