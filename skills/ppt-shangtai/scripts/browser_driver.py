"""Locate Chromium and run an isolated CDP or command-line session."""

import base64
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
import time

from _deck import InputError


ENV_BROWSER = 'HTML2PPTX_BROWSER'
SHELL_CACHE = Path.home() / '.cache' / 'html2pptx' / 'chrome-headless-shell'
SHELL_VERSION = '158.0.8127.107'
SHELL_BASE = 'https://storage.googleapis.com/chrome-for-testing-public'
SHELL_BYTES = {'mac-arm64': 105065585, 'mac-x64': 111826542, 'win64': 129064493,
               'linux64': 132004236, 'linux-arm64': 129988285}
FLAGS = ['--headless=new', '--disable-gpu', '--use-mock-keychain', '--password-store=basic', '--no-first-run',
         '--disable-background-networking', '--allow-file-access-from-files', '--force-device-scale-factor=1',
         '--force-color-profile=srgb', '--hide-scrollbars', '--window-size=1920,1080']
LAYOUT = re.compile(r'<script id="__layout_json"[^>]*>([\w+/=]+)</script>')


def shell_platform():
    arm = platform.machine().lower() in {'arm64', 'aarch64'}
    return {'Darwin': 'mac-arm64' if arm else 'mac-x64', 'Windows': 'win64',
            'Linux': 'linux-arm64' if arm else 'linux64'}.get(platform.system())


def executable(value):
    path = Path(value).expanduser()
    if path.is_file() and os.access(path, os.X_OK):
        return str(path.resolve())
    if path.parent == Path('.') and (found := shutil.which(str(value))):
        return str(Path(found).resolve())
    return None


def browser_path(explicit=None):
    for specified, origin in ((explicit, '--browser'), (os.environ.get(ENV_BROWSER), ENV_BROWSER)):
        if specified:
            path = executable(specified)
            if path:
                return path
            raise InputError(f'{origin} 指向的浏览器不可执行。请检查路径 {specified}')
    system = platform.system()
    names = ('google-chrome', 'google-chrome-stable', 'microsoft-edge', 'microsoft-edge-stable', 'chromium', 'chromium-browser')
    candidates = []
    if system == 'Darwin':
        for directory in (Path('/Applications'), Path.home() / 'Applications'):
            for name in ('Google Chrome', 'Microsoft Edge', 'Chromium', 'Google Chrome for Testing'):
                candidates.append(directory / f'{name}.app' / 'Contents' / 'MacOS' / name)
    elif system == 'Windows':
        for variable in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA'):
            if location := os.environ.get(variable):
                root = Path(location)
                candidates.extend(root / s for s in ('Google/Chrome/Application/chrome.exe', 'Microsoft/Edge/Application/msedge.exe',
                                                      'Chromium/Application/chrome.exe'))
        names = ('chrome.exe', 'msedge.exe', 'chromium.exe')
    elif system == 'Linux':
        candidates.extend(Path('/usr/bin') / name for name in names)
        candidates += ['/opt/google/chrome/chrome', '/opt/microsoft/msedge/msedge', '/snap/bin/chromium']
    if system != 'Windows':
        names += ('chrome', 'msedge')
    candidates.extend(found for name in names if (found := shutil.which(name)))
    for candidate in candidates:
        if path := executable(candidate):
            return path

    plat = shell_platform()
    if plat and SHELL_CACHE.is_dir():
        binary = 'chrome-headless-shell.exe' if system == 'Windows' else 'chrome-headless-shell'
        versions = sorted((p for p in SHELL_CACHE.iterdir() if p.is_dir() and re.fullmatch(r'[0-9]+(?:\.[0-9]+){3}', p.name)),
                          key=lambda p: tuple(map(int, p.name.split('.'))), reverse=True)
        for version in versions:
            for candidate in (version / f'chrome-headless-shell-{plat}' / binary, version / binary):
                if path := executable(candidate):
                    return path
    if plat:
        size = f'，压缩包约 {SHELL_BYTES[plat]/1048576:.1f} MiB' if plat in SHELL_BYTES else ''
        url = f'{SHELL_BASE}/{SHELL_VERSION}/{plat}/chrome-headless-shell-{plat}.zip'
        raise InputError(f'没有找到可用浏览器。见 scripts/README.md「找浏览器和下载后台浏览器」，或者照安装提示词装好 Chrome / Edge。'
                         f' 官方 headless shell{size}，下载地址 {url}，缓存目录 {SHELL_CACHE}/{SHELL_VERSION}/。')
    raise InputError('没有找到可用浏览器。见 scripts/README.md「找浏览器和下载后台浏览器」，或者照安装提示词装好 Chrome / Edge。')


def cdp_node():
    node = shutil.which('node')
    if node:
        try:
            result = subprocess.run([node, '-e', 'process.exit(+process.versions.node.split(".")[0]>=22 && '
                                                 'typeof WebSocket==="function" && typeof fetch==="function" ? 0 : 1)'],
                                    capture_output=True, check=False, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode == 0:
            return node
    return None


def dump_dom(browser, url, shot, temp, label, virtual_ms):
    start = time.monotonic()
    attempts = []
    for budget in dict.fromkeys((virtual_ms, max(7000, virtual_ms))):
        profile = Path(tempfile.mkdtemp(prefix='profile-', dir=temp))
        args = [*FLAGS, f'--user-data-dir={profile}', '--dump-dom', f'--virtual-time-budget={budget}',
                f'--screenshot={shot}', url]
        with subprocess.Popen([browser, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                stdout, stderr = proc.communicate(timeout=35)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    stdout, stderr = proc.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    stdout, stderr = proc.communicate()
            identifier = f'{label}-{budget}'
            log = temp / f'{identifier}.stderr'
            log.write_bytes(stderr)
            attempts.append({'pid': proc.pid, 'status': proc.returncode, 'log': str(log), 'profile': str(profile), 'args': args})
            matched = LAYOUT.search(stdout.decode('utf-8', 'replace'))
            if matched and proc.returncode == 0 and shot.is_file():
                manifest = json.loads(base64.b64decode(matched[1]))
                return {'ms': round((time.monotonic() - start)*1000), 'manifest': manifest,
                        **attempts[-1], 'attempts': attempts}
            (temp / f'{identifier}.stdout').write_bytes(stdout)
    raise InputError(f'{label} 无法从 headless 浏览器读到完成后的排版。请核对页面和字体，或启用 Node 22+ 再跑。日志在 {temp}')
