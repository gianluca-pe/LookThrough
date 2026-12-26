# Build from the worktree root using desktop/preview.spec.
from pathlib import Path
from runpy import run_path

root = Path(SPECPATH).parent
# Read the same constants as the app without loading Flask during packaging.
release = run_path(str(root / 'app/version.py'))
name = 'LookThrough'
data = [(str(root / path), path) for path in ('app/templates', 'app/static')]
data += [(str(path), 'migrations') for path in
         (root / 'migrations' / item for item in ('alembic.ini', 'env.py', 'script.py.mako'))]
data.append((str(root / 'migrations/versions/*.py'), 'migrations/versions'))
a = Analysis([str(root / 'desktop/main.py')], pathex=[str(root)], datas=data,
             hiddenimports=['logging.config'], excludes=['pytest', 'webview'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=name, console=False)
coll = COLLECT(exe, a.binaries, a.datas, name=name)
app = BUNDLE(coll, name=name + '.app', bundle_identifier='local.lookthrough.mac',
             icon=str(root / 'build/preview.icns'),
             version=release['MAC_SHORT_VERSION'],
             info_plist={'CFBundleVersion': str(release['BUILD']),
                         'NSHighResolutionCapable': True, 'CFBundleDisplayName': name,
                         'NSAppTransportSecurity': {'NSAllowsLocalNetworking': True}})
