"""Local CLI; no network, model, clock or outbound messaging operations."""

import argparse
from pathlib import Path
import sys

from .core import InputError, read_and_process
from .render import render_outputs


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'error: {message}\n')


def main(argv=None) -> int:
    parser = ArgumentParser(description='Clean synthetic leads into pending human handoffs.')
    parser.add_argument('command', choices=('process', 'verify'))
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--as-of', required=True)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        payload = read_and_process(args.input, args.as_of)
        outputs = render_outputs(payload)
        if args.command == 'verify':
            mismatches = []
            for name, expected in outputs.items():
                path = args.output_dir / name
                try:
                    actual = path.read_bytes()
                except OSError:
                    mismatches.append(f'{name} (missing or unreadable)')
                    continue
                if actual != expected:
                    mismatches.append(f'{name} (different bytes)')
            if mismatches:
                print('Verification failed: ' + ', '.join(mismatches), file=sys.stderr)
                return 1
            print('Verified all 5 output files; byte consistency only, not authenticity.')
            return 0
        input_target = args.input.resolve()
        conflicts = []
        for name in outputs:
            target = args.output_dir / name
            if target.resolve() == input_target or (target.exists() and target.samefile(args.input)):
                conflicts.append(name)
        if conflicts:
            raise InputError('Output files must not overwrite the input CSV: ' + ', '.join(conflicts))
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for name, content in outputs.items():
            (args.output_dir / name).write_bytes(content)
        counts = payload['summary']
        print(f"Wrote 5 files: {counts['valid_rows']} valid rows, {counts['groups']} pending groups, "
              f"{counts['collapsed_eligible_duplicate_rows']} eligible duplicate rows collapsed.")
        return 2 if (counts['invalid_rows'] or counts['do_not_contact'] or counts['needs_review']) else 0
    except (InputError, OSError) as error:
        print(f'Input/output error: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
