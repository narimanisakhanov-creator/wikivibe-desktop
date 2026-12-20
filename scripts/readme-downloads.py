"""Refresh versioned README links from paginated GitHub Releases JSON."""

import json
from pathlib import Path
import re
import sys

BASE = 'https://github.com/wikivibe-dev/wikivibe-desktop/releases/'
VERSION = r'[0-9]+\.[0-9]+\.[0-9]+-preview\.[0-9]+'


def latest(pages):
    builds = {}
    for page in pages:
        for release in page:
            tag = release['tag_name']
            match = re.fullmatch(r'(linux-)?v(' + VERSION + ')', tag)
            if not match or release['draft'] or not release['published_at']:
                continue
            linux = bool(match[1])
            version = match[2]
            build = version.split('.')[-1]
            if linux:
                stem = 'wikivibe-linux_' + version.replace('-', '.') + '_amd64.'
                files = [stem + 'deb', stem + 'AppImage']
            else:
                files = [f'WikiVibe-preview{build}.dmg']
            uploaded = {a['name'] for a in release['assets'] if a['state'] == 'uploaded' and a['size'] > 0}
            if all(f in uploaded and f + '.sha256' in uploaded for f in files):
                key = tuple(map(int, version.replace('-preview.', '.').split('.')))
                if linux not in builds or key > builds[linux][0]:
                    builds[linux] = (key, tag, build, files)
    return builds


def refresh(pages):
    main = Path('README.md')
    guide = Path('linux/README.md')
    text = main.read_text()
    linux_text = guide.read_text()
    for linux, (_, tag, build, files) in latest(pages).items():
        prefix = 'linux-v' if linux else 'v'
        old_tag = prefix + VERSION
        text = re.sub(re.escape(BASE + 'tag/') + old_tag + r'(?=\))', BASE + 'tag/' + tag, text)
        for name in files:
            suffix = re.escape(Path(name).suffix)
            pattern = re.escape(BASE + 'download/') + old_tag + r'/[^/)\s]+' + suffix + r'(?=\))'
            text, count = re.subn(pattern, BASE + 'download/' + tag + '/' + name, text)
            if count != 1:
                raise ValueError(f'Expected one download link for {name}, found {count}')
        row = 'Linux' if linux else 'macOS'
        text, count = re.subn(rf'(?m)^(\| {row} .*?Preview )[0-9]+', rf'\g<1>{build}', text)
        if count != 1:
            raise ValueError(f'Missing or duplicate {row} version label')
        if linux:
            linux_text, count = re.subn(r'(?m)^\*\*Preview [0-9]+\*\*', f'**Preview {build}**', linux_text)
            if count != 1:
                raise ValueError('Missing or duplicate Linux guide version')
    main.write_text(text)
    guide.write_text(linux_text)


if __name__ == '__main__':
    refresh(json.load(sys.stdin))
