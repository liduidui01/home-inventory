#!/usr/bin/env python3
"""Optionally package public skill sources for external use; not part of normal release builds."""
from pathlib import Path
import json
import zipfile

ROOT = Path(__file__).resolve().parents[1]

def main():
    folder = ROOT / 'skills/household-organizer'
    json.loads((folder / 'assets/example.json').read_text())
    target = ROOT / 'web/public/ai-household-skill.zip'
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name in ('SKILL.md', 'references/fields.md', 'assets/example.json'):
            info = zipfile.ZipInfo('household-organizer/' + name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, (folder / name).read_bytes())
    print(target)

if __name__ == '__main__':
    main()
