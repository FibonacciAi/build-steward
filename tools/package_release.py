#!/usr/bin/env python3
"""Create and inspect a deterministic plugin-only archive. No network or user data."""
import argparse
import hashlib
import json
import stat
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/build-steward'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    subprocess.run(['python3',str(ROOT/'tools/check_package.py')],check=True)
    destination=args.output.absolute()
    if destination.exists() or destination.is_symlink():parser.error('output already exists')
    if destination.is_relative_to(PLUGIN):parser.error('output must be outside the plugin')
    files=[]
    for path in sorted(PLUGIN.rglob('*')):
        if path.is_symlink():parser.error('plugin contains a symlink')
        if '__pycache__' in path.parts or path.suffix=='.pyc':continue
        if path.is_file():files.append(path)
    with zipfile.ZipFile(destination,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
        for path in files:
            name='build-steward/'+path.relative_to(PLUGIN).as_posix()
            info=zipfile.ZipInfo(name,date_time=(2026,10,11,0,0,0));info.external_attr=(stat.S_IFREG|0o644)<<16
            archive.writestr(info,path.read_bytes(),compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    with zipfile.ZipFile(destination) as archive:
        assert archive.testzip() is None
        names=archive.namelist()
        assert len(names)==len(set(names)) and all(n.startswith('build-steward/') and '..' not in Path(n).parts for n in names)
        assert not any('.git' in Path(n).parts or '__pycache__' in Path(n).parts or n.endswith('.pyc') for n in names)
        manifest=json.loads(archive.read('build-steward/plugin.json'))
        compatibility=json.loads(archive.read('build-steward/.codex-plugin/plugin.json'))
        assert manifest['name']==compatibility['name']=='build-steward'
        assert manifest['version']==compatibility['version']=='0.2.0'
        assert not any('apps' in json.dumps(json.loads(archive.read(n))) for n in names if n.endswith('plugin.json'))
        for key in ['logo','composerIcon']:
            icon=manifest['extensions']['com.openai']['interface'][key].removeprefix('./')
            assert 'build-steward/'+icon in names
        for path in files:
            if path.suffix=='.png':continue
            content=archive.read('build-steward/'+path.relative_to(PLUGIN).as_posix()).decode()
            assert str(Path.home()) not in content and '/Users/' not in content
    digest=hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix(destination.suffix+'.sha256').write_text(digest+'  '+destination.name+'\n')
    print(json.dumps({'version':manifest['version'],'bytes':destination.stat().st_size,'files':len(files),'sha256':digest,'zip_validation':'passed'}))

if __name__=='__main__':main()
