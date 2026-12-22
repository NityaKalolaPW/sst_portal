"""Rebuild ignored local files from read-only connector snapshots. No network."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.directory import build_directory


def main():
    path = ROOT / 'local/source-snapshots.json'
    if not path.exists():
        raise SystemExit('No source snapshot. See docs/source-inventory.md. No sample data substituted.')
    snapshots = json.loads(path.read_text(encoding='utf-8-sig'))
    directory, review = build_directory(snapshots)
    for name, data in [('directory', directory), ('review', review)]:
        out = ROOT / f'local/{name}.json'
        temporary = out.with_suffix('.json.tmp')
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        temporary.replace(out)
    print(f"Imported {len(directory['forms'])} forms and {len(directory['escalations'])} escalation entries.")
    print(f"Held {len(review['escalations'])} escalation rows and {len(review['responses'])} responses for review.")


if __name__ == '__main__':
    main()
