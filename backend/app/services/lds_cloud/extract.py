"""Datasets of a rented machine's save, written as a full backup by an LDS of their own.

Run by ``exchange`` in a separate process, whose data folder is a copy of the machine's base beside its
files: the base of a machine that belonged to a stranger is never this computer's own. Prints one JSON
object per line, the result last.
"""
import json
import sys


def main(archive, ids):
    from ... import create_app
    from ...config import LOCAL_USER
    app = create_app({'TESTING': True})            # no worker, no log file: only the services
    with app.app_context():
        from .. import full_backup
        result = full_backup.build_full_backup(
            LOCAL_USER, archive, only=ids, check_disk=False, include_loras=True, include_studio=True,
            progress=lambda done, total, name: print(json.dumps({'done': done, 'total': total}), flush=True))
    print(json.dumps({'made': result['datasets_backed_up'],
                      'skipped': [str(item.get('reason') or '') for item in result['skipped']]}), flush=True)


if __name__ == '__main__':
    main(sys.argv[1], {int(value) for value in sys.argv[2:]})
