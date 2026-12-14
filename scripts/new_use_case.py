"""Start a new use case from this template: rename the example namespace, then run the offline checks.

Dry run by default; --apply writes. Usage:
  python scripts/new_use_case.py --repo aws-<country>-<industry>-<use-case> \
      --db-prefix <COUNTRY>_<DOMAIN> --name-prefix <short-kebab-prefix> [--apply]

It renames identifiers only. The example's domain content (company, regions, data generator, KPIs,
personas, SOPs, Business Impact and Key Demo Numbers) still has to be localised: see AGENTS.md.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_REPO = 'aws-sea-demo-template'
EXAMPLE = {'db_prefix': 'SINGAPORE_RETAIL_CUSTOMER_360', 'name_prefix': 'sg-retail-customer-360'}
EXAMPLE_TERMS = ('Kopi Lane', 'Singapore', 'SGD', 'cohort', 'loyalty', 'planning area', 'Wen Hui Chua', 'Hafiz Osman')
SKIP_PARTS = {'.git', 'node_modules', '.next', '__pycache__'}
SKIP_NAMES = {'package-lock.json', 'package.json', 'new_use_case.py'}
TEMPLATE_BLOCK = re.compile(r'<!-- template:start -->.*?<!-- template:end -->\n+', re.S)


def object_prefix(name_prefix):
    return name_prefix.upper().replace('-', '_')


def check_args(repo, db_prefix, name_prefix):
    if not re.fullmatch(r'aws-[a-z]+(-[a-z0-9]+){2,}', repo):
        raise ValueError('--repo must look like aws-<country>-<industry>-<use-case>')
    if not re.fullmatch(r'[A-Z][A-Z0-9]*(_[A-Z0-9]+)+', db_prefix) or len(db_prefix) > 60:
        raise ValueError('--db-prefix must be upper snake case like MALAYSIA_HALAL_CERT, at most 60 characters')
    # The S3 bucket is <name-prefix>-<12-digit account>-<region> and must stay within 63 characters.
    if not re.fullmatch(r'[a-z][a-z0-9]*(-[a-z0-9]+)+', name_prefix) or len(name_prefix) > 30:
        raise ValueError('--name-prefix must be short kebab case like my-halal-cert, at most 30 characters')
    if db_prefix == EXAMPLE['db_prefix'] or name_prefix == EXAMPLE['name_prefix']:
        raise ValueError('choose prefixes that differ from the template example')


def text_files(root):
    for path in sorted(root.rglob('*')):
        if path.is_file() and not SKIP_PARTS & set(path.relative_to(root).parts) and path.name not in SKIP_NAMES:
            try:
                yield path, path.read_text()
            except UnicodeDecodeError:
                continue


def plan(root, db_prefix, name_prefix):
    # Longest first, so no replacement rewrites part of another.
    pairs = sorted([(EXAMPLE['db_prefix'], db_prefix),
                    (object_prefix(EXAMPLE['name_prefix']), object_prefix(name_prefix)),
                    (EXAMPLE['name_prefix'], name_prefix)], key=lambda pair: -len(pair[0]))
    changes = []
    for path, text in text_files(root):
        new = text
        for old, replacement in pairs:
            new = new.replace(old, replacement)
        if path.name == 'README.md':
            new = TEMPLATE_BLOCK.sub('', new)
        if new != text:
            changes.append((path, new, sum(text.count(old) for old, _ in pairs)))
    return changes


def leftovers(root):
    counts = {}
    for path, text in text_files(root):
        for term in EXAMPLE_TERMS:
            hits = len(re.findall(re.escape(term), text, re.I))
            if hits:
                counts[term] = counts.get(term, 0) + hits
    return counts


def run_checks(root, repo):
    env = dict(os.environ, GITHUB_REPOSITORY=f'local/{repo}')
    for command in ([sys.executable, '-m', 'pytest', 'aws', 'snowflake', 'quicksight', '-q', '-p', 'no:cacheprovider'],
                    [sys.executable, 'scripts/validate_contract.py']):
        result = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True)
        print(f"{'ok  ' if result.returncode == 0 else 'FAIL'} {' '.join(command[1:])}: "
              f"{(result.stdout.strip().splitlines() or [''])[-1]}")
        if result.returncode:
            print(result.stdout[-2000:] + result.stderr[-2000:])
            return False
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--repo', required=True, help='new repository name, aws-<country>-<industry>-<use-case>')
    ap.add_argument('--db-prefix', required=True, help='database prefix; builds use <DB_PREFIX>_SNOWFLAKE and _AWS')
    ap.add_argument('--name-prefix', required=True, help='kebab-case prefix for AWS, QuickSight, SPCS and image names')
    ap.add_argument('--apply', action='store_true', help='write the changes; otherwise print the plan')
    args = ap.parse_args()
    check_args(args.repo, args.db_prefix, args.name_prefix)
    contract_path = ROOT / 'demo_contract.json'
    contract = json.loads(contract_path.read_text())
    if contract['repo'] != TEMPLATE_REPO:
        raise SystemExit(f"demo_contract.json repo is '{contract['repo']}', not {TEMPLATE_REPO}: already renamed?")

    changes = plan(ROOT, args.db_prefix, args.name_prefix)
    print(f"{'Applying' if args.apply else 'Dry run'}: {args.repo}, databases {args.db_prefix}_SNOWFLAKE and "
          f"{args.db_prefix}_AWS, objects {object_prefix(args.name_prefix)}_*, resources {args.name_prefix}-*")
    for path, _, hits in changes:
        print(f'  {path.relative_to(ROOT)}: {hits} replacement(s)')
    if not args.apply:
        print('Nothing written. Re-run with --apply.')
        return 0

    for path, new, _ in changes:
        path.write_text(new)
    contract = json.loads(contract_path.read_text())
    contract['repo'] = args.repo
    contract_path.write_text(json.dumps(contract, indent=2, ensure_ascii=False) + '\n')
    print('demo_contract.json: repo set to', args.repo)

    if not run_checks(ROOT, args.repo):
        return 1
    print('\nNamespace renamed and offline checks pass. Still to localise (see "Adding or localising a use case" '
          'in AGENTS.md):')
    for term, hits in sorted(leftovers(ROOT).items(), key=lambda item: -item[1]):
        print(f'  {hits:4} mention(s) of example term "{term}"')
    return 0


if __name__ == '__main__':
    sys.exit(main())
