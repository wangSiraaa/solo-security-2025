"""Check fictional configuration proposals without deploying them."""

import argparse
import json
from pathlib import Path

from . import catalog, proposals
from .appeal import Workbench
from .register import load as load_register


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('catalog', type=Path)
    sub = parser.add_subparsers(dest='action', required=True)
    inspect = sub.add_parser('show')
    inspect.add_argument('stage')
    preview = sub.add_parser('preview')
    preview.add_argument('proposal', type=Path)
    appeal = sub.add_parser('appeal')
    appeal.add_argument('case', type=Path)
    appeal.add_argument('--side', choices=('school', 'pupil'), default='school')
    options = parser.parse_args()
    try:
        if options.action == 'appeal':
            register = load_register(options.catalog)
            case = json.loads(options.case.read_text(encoding='utf-8'))
            bench = Workbench(register, case).run(case.get('operations', []))
            result = bench.pupil_view() if options.side == 'pupil' else bench.school_view()
            out = {'revision': register.catalog.revision, 'side': options.side, 'result': result}
        else:
            inventory = catalog.load(options.catalog)
            if options.action == 'show':
                result = catalog.current(inventory, options.stage)
            else:
                result = proposals.preview(inventory, proposals.load(options.proposal))
            out = {'revision': inventory.revision, 'result': result}
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(2, f'{error}\n')
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
