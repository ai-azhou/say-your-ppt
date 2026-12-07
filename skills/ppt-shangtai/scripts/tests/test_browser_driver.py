import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import browser_driver


UNIX_NAMES = ('google-chrome', 'google-chrome-stable', 'microsoft-edge', 'microsoft-edge-stable',
              'chromium', 'chromium-browser', 'chrome', 'msedge')
WINDOWS_NAMES = ('chrome.exe', 'msedge.exe', 'chromium.exe')


class BrowserPathTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.cache = self.root / 'cache'
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.object(browser_driver, 'SHELL_CACHE', self.cache))
        self.which = self.enterContext(patch.object(browser_driver.shutil, 'which', return_value=None))

    def make_executable(self, relative):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        path.chmod(0o700)
        return str(path.resolve())

    def test_path_only_browser_on_each_platform(self):
        for system, names in (('Darwin', UNIX_NAMES), ('Linux', UNIX_NAMES), ('Windows', WINDOWS_NAMES)):
            with patch.object(browser_driver.platform, 'system', return_value=system):
                for available in names:
                    with self.subTest(system=system, available=available):
                        path = str(self.root / 'bin' / available)
                        self.which.side_effect = {available: path}.get
                        with patch.object(browser_driver, 'executable', side_effect={path: path}.get):
                            self.assertEqual(browser_driver.browser_path(), path)

    def test_explicit_environment_install_path_and_cache_priority(self):
        explicit = self.make_executable('explicit.exe')
        preferred = self.make_executable('environment.exe')
        installed = self.make_executable('installed/Google/Chrome/Application/chrome.exe')
        on_path = self.make_executable('bin/chrome.exe')
        self.make_executable('cache/100.9.0.0/chrome-headless-shell.exe')
        newest = self.make_executable('cache/100.10.0.0/chrome-headless-shell-win64/chrome-headless-shell.exe')
        os.environ[browser_driver.ENV_BROWSER] = preferred
        os.environ['ProgramFiles(x86)'] = str(self.root / 'installed')
        self.which.side_effect = {'chrome.exe': on_path}.get

        with patch.object(browser_driver.platform, 'system', return_value='Windows'):
            self.assertEqual(browser_driver.browser_path(explicit), explicit)
            self.assertEqual(browser_driver.browser_path(), preferred)
            del os.environ[browser_driver.ENV_BROWSER]
            self.assertEqual(browser_driver.browser_path(), installed)
            del os.environ['ProgramFiles(x86)']
            self.assertEqual(browser_driver.browser_path(), on_path)
            self.which.side_effect = None
            self.assertEqual(browser_driver.browser_path(), newest)

    def test_testing_bundle_candidate_in_user_applications(self):
        bundle = 'Google Chrome for Testing'
        installed = self.make_executable(f'Applications/{bundle}.app/Contents/MacOS/{bundle}')
        on_path = self.make_executable('bin/chrome')
        paths = {Path(path): path for path in (installed, on_path)}
        self.which.side_effect = {'chrome': on_path}.get
        with patch.object(browser_driver.platform, 'system', return_value='Darwin'), \
             patch.object(Path, 'home', return_value=self.root), \
             patch.object(browser_driver, 'executable', side_effect=lambda path: paths.get(Path(path).resolve())):
            self.assertEqual(browser_driver.browser_path(), installed)


if __name__ == '__main__':
    unittest.main()

