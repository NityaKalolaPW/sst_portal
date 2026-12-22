"""Create a one-time local access link. This is not PW Google SSO."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.announcements import AnnouncementStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['invite', 'list'])
    parser.add_argument('--name')
    parser.add_argument('--role', choices=['admin', 'agent'])
    parser.add_argument('--user-id', type=int, help='Reissue access for an existing user, retaining read history')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--output', help='Optional local file for the private access link')
    args = parser.parse_args()
    if args.action == 'invite':
        if args.user_id is None and (not args.name or not args.role):
            parser.error('New users require --name and --role; existing users use --user-id')
        if args.user_id is not None and (args.name or args.role):
            parser.error('Existing access uses --user-id only; names/roles are not changed')
    store = AnnouncementStore(ROOT / 'local/announcements.sqlite3')
    if args.action == 'list':
        for user in store.users():
            print(f"{user['id']}\t{user['role']}\t{user['name']}")
        return
    output = None
    if args.output:
        output = Path(args.output).resolve()
        if not output.is_relative_to((ROOT / 'local').resolve()):
            parser.error('Access-link output must stay inside ignored local/')
        if output.exists():
            parser.error('Choose a new output path; existing access links are not overwritten')
    token = store.invite(args.name, args.role, args.user_id)
    message = f'http://127.0.0.1:{args.port}/#access={token}\n\nSingle-use local access link; expires in 24 hours. Keep private.\n'
    if output:
        output.write_text(message, encoding='utf-8')
        print(f'Private access link saved to {output}')
    else:
        print(message)


if __name__ == '__main__':
    main()
