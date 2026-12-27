import argparse
import configparser
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parent
PLUGIN = 'QGIS_休息点沿线测距'
FILES = (
    '__init__.py', 'plugin.py', 'panel.py', 'route.py', 'canvas.py', 'drawing.py', 'language.py',
    'stay.py', 'storage.py', 'metadata.txt', 'route.svg', 'LICENSE', 'README.md', 'README.zh-CN.md',
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--tag', help='Require a release tag matching metadata.txt')
    parser.add_argument('--output', type=Path, default=ROOT.parent / f'{PLUGIN}.zip')
    args = parser.parse_args()
    metadata = configparser.ConfigParser(interpolation=None)
    metadata.read(ROOT / 'metadata.txt', encoding='utf-8')
    version = metadata['general']['version']
    if not re.fullmatch(r'\d+\.\d+\.\d+', version) or (args.tag and args.tag != f'v{version}'):
        parser.error(f'Expected v{version}, got {args.tag}')
    if args.output.suffix.lower() != '.zip':
        parser.error('Output must be a ZIP file')
    draft = args.output.with_suffix('.zip.tmp')
    try:
        with ZipFile(draft, 'w') as archive:
            for name in FILES:
                contents = (ROOT / name).read_bytes().replace(b'\r\n', b'\n')
                if name.endswith('.py'):
                    compile(contents, name, 'exec')
                entry = ZipInfo(f'{PLUGIN}/{name}')
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, contents, compress_type=ZIP_DEFLATED)
        with ZipFile(draft) as archive:
            if archive.testzip() or len(archive.namelist()) != len(FILES):
                raise ValueError('Invalid plugin archive')
        draft.replace(args.output)
    finally:
        draft.unlink(missing_ok=True)
    print(f'{version}: {args.output}')


if __name__ == '__main__':
    main()
