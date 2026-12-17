# FusionAlign - opstarter met automatische updates via GitHub.
#
# Dit bestand laadt de eigenlijke tool (fusionalign_core.py) en houdt de add-in up-to-date:
#   1. Bij het starten van Fusion wordt een eerder klaargezette update eerst geinstalleerd.
#   2. Daarna kijkt een achtergrondtaak op GitHub of er een nieuwere versie is
#      (het "version"-veld in FusionAlign.manifest op de main-branch). Zo ja, dan wordt die
#      gedownload en klaargezet; bij de volgende start van Fusion is hij actief.
#
# Nieuwe versie uitrollen: verhoog "version" in FusionAlign.manifest en push naar main.

import importlib.util
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import traceback
import urllib.request
import zipfile

import adsk.core

GITHUB_REPO = 'Rendermaster69/FusionAlign'
GITHUB_BRANCH = 'main'
ADDIN_DIR_IN_REPO = 'FusionAlign'

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE_DIR = os.path.join(HERE, '_update')
MANIFEST = 'FusionAlign.manifest'

_core = None


# --------------------------------------------------------------------------------------------
# Versies
# --------------------------------------------------------------------------------------------

def _read_version(folder):
    try:
        with open(os.path.join(folder, MANIFEST), encoding='utf-8') as f:
            return json.load(f).get('version', '0')
    except Exception:
        return '0'


def _vtuple(v):
    out = []
    for part in str(v).split('.'):
        num = ''.join(ch for ch in part if ch.isdigit())
        out.append(int(num) if num else 0)
    return tuple(out)


# --------------------------------------------------------------------------------------------
# Klaargezette update installeren (bij het starten, voordat de tool geladen wordt)
# --------------------------------------------------------------------------------------------

def _apply_staged_update():
    """Geeft de nieuwe versie terug als er een update is geinstalleerd, anders None."""
    src = os.path.join(STAGE_DIR, ADDIN_DIR_IN_REPO)
    if not os.path.isfile(os.path.join(src, MANIFEST)):
        shutil.rmtree(STAGE_DIR, ignore_errors=True)
        return None
    new_v = _read_version(src)
    if _vtuple(new_v) <= _vtuple(_read_version(HERE)):
        shutil.rmtree(STAGE_DIR, ignore_errors=True)
        return None
    # Eerst controleren of alle Python-bestanden geldig zijn, pas dan kopieren.
    for root, _dirs, files in os.walk(src):
        for name in files:
            if name.endswith('.py'):
                path = os.path.join(root, name)
                with open(path, encoding='utf-8') as f:
                    compile(f.read(), path, 'exec')
    for root, _dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        dst_root = HERE if rel == '.' else os.path.join(HERE, rel)
        os.makedirs(dst_root, exist_ok=True)
        for name in files:
            shutil.copy2(os.path.join(root, name), os.path.join(dst_root, name))
    shutil.rmtree(STAGE_DIR, ignore_errors=True)
    return new_v


# --------------------------------------------------------------------------------------------
# Op de achtergrond controleren en downloaden
# --------------------------------------------------------------------------------------------

def _download(url, timeout=15):
    try:
        ctx = ssl.create_default_context()
        req = urllib.request.Request(url, headers={'User-Agent': 'FusionAlign-updater', 'Cache-Control': 'no-cache'})
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return r.read()
    except Exception:
        # Terugval (vooral macOS, waar Python soms geen certificaten vindt): curl van het systeem.
        out = subprocess.run(['curl', '-fsSL', '--max-time', str(timeout), url],
                             capture_output=True, check=True)
        return out.stdout


def _check_and_stage():
    try:
        base = 'https://raw.githubusercontent.com/{}/{}/{}/'.format(GITHUB_REPO, GITHUB_BRANCH, ADDIN_DIR_IN_REPO)
        remote = json.loads(_download(base + MANIFEST).decode('utf-8'))
        remote_v = remote.get('version', '0')
        if _vtuple(remote_v) <= _vtuple(_read_version(HERE)):
            return
        if _vtuple(remote_v) <= _vtuple(_read_version(os.path.join(STAGE_DIR, ADDIN_DIR_IN_REPO))):
            return  # al klaargezet
        data = _download('https://github.com/{}/archive/refs/heads/{}.zip'.format(GITHUB_REPO, GITHUB_BRANCH), 60)
        tmp = tempfile.mkdtemp(prefix='fusionalign_')
        try:
            zpath = os.path.join(tmp, 'repo.zip')
            with open(zpath, 'wb') as f:
                f.write(data)
            with zipfile.ZipFile(zpath) as z:
                z.extractall(tmp)
            top = [d for d in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, d))]
            src = os.path.join(tmp, top[0], ADDIN_DIR_IN_REPO) if top else None
            if not src or not os.path.isfile(os.path.join(src, MANIFEST)):
                return
            shutil.rmtree(STAGE_DIR, ignore_errors=True)
            os.makedirs(STAGE_DIR, exist_ok=True)
            shutil.copytree(src, os.path.join(STAGE_DIR, ADDIN_DIR_IN_REPO))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    except Exception:
        pass  # geen internet of GitHub onbereikbaar: volgende keer opnieuw proberen


# --------------------------------------------------------------------------------------------
# Add-in start / stop
# --------------------------------------------------------------------------------------------

def _load_core():
    path = os.path.join(HERE, 'fusionalign_core.py')
    spec = importlib.util.spec_from_file_location('fusionalign_core', path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['fusionalign_core'] = mod
    spec.loader.exec_module(mod)
    return mod


def run(context):
    global _core
    ui = adsk.core.Application.get().userInterface
    updated = None
    try:
        updated = _apply_staged_update()
    except Exception:
        shutil.rmtree(STAGE_DIR, ignore_errors=True)
    try:
        _core = _load_core()
        _core.run(context)
    except Exception:
        ui.messageBox('FusionAlign kon niet starten\n' + traceback.format_exc())
        return
    if updated:
        ui.messageBox('FusionAlign is bijgewerkt naar versie {}.'.format(updated), 'FusionAlign')
    threading.Thread(target=_check_and_stage, daemon=True).start()


def stop(context):
    global _core
    try:
        if _core:
            _core.stop(context)
    finally:
        _core = None
