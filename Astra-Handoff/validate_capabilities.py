#!/usr/bin/env python3
"""Check ALAM CAD operation registry shape, task graph and pinned source links."""
import argparse
import json
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
FIELDS = {'paths', 'symbols', 'dependencies', 'data_models', 'algorithms',
          'current_api', 'proposed_api', 'tests', 'verification_notes'}
NAME = re.compile(r'[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)+')

def require(ok, message):
    if not ok:
        raise ValueError(message)

def load(file):
    return json.loads(file.read_text(encoding='utf-8-sig'))

def validate_registry(file):
    data = load(file)
    require(data['schema_version'] == '0.1.0', 'Unsupported registry schema')
    revision = data['source_revision']
    require(re.fullmatch(r'[a-f0-9]{40}', revision), 'Expected a pinned Git revision')
    # Compact source exports retain the exact upstream tree as a parent snapshot, but not the original history.
    # Never use the current working tree as proof for a pinned source path.
    tree = revision
    if subprocess.run(['git', '-C', str(REPO), 'cat-file', '-e', revision + '^{commit}'],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        known_tree = {'1f667ac525d6b29f66e28f75daefec7ee619c571': '4c62ae0cd6f7fdc1a3422ab86cceaa6bd8f6d11a'}
        require(revision in known_tree, 'Pinned upstream revision unavailable; fetch it from upstream')
        tree = known_tree[revision]
        require(subprocess.check_output(['git', '-C', str(REPO), 'cat-file', '-t', tree]).strip() == b'tree',
                'The exact pinned upstream tree is missing; clone the full source branch without --depth')
    paths = set(subprocess.check_output(
        ['git', '-C', str(REPO), 'ls-tree', '-rz', '--name-only', tree]
    ).decode('utf-8').split(chr(0)))
    ids, seen = set(), set()
    for row in data['operations']:
        require(set(row) == FIELDS | {'id', 'title'}, 'Unexpected operation fields')
        ident = row['id']
        require(NAME.fullmatch(ident) and ident not in ids, f'Duplicate or invalid ID: {ident}')
        ids.add(ident)
        require(isinstance(row['title'], str) and row['title'].strip(), f'Missing title: {ident}')
        for field in FIELDS:
            value = row[field]
            require(isinstance(value, list) and all(isinstance(x, str) and x.strip()
                    for x in value), f'Invalid {field}: {ident}')
        require(row['paths'] and row['current_api'], f'Missing source evidence: {ident}')
        for source in row['paths'] + row['tests']:
            require(source in paths, f'Path not tracked at pin: {ident}: {source}')
            seen.add(source)
    require(bool(ids), 'Empty operation registry')
    return len(ids), len(seen), revision

def validate_tasks(file):
    tasks = load(file)['tasks']
    graph = {}
    for task in tasks:
        identifier = task['id']
        require(NAME.fullmatch(identifier) and identifier not in graph,
                f'Duplicate or invalid task: {identifier}')
        dependencies = task['depends_on']
        require(isinstance(dependencies, list) and len(dependencies) == len(set(dependencies)),
                f'Invalid dependencies: {identifier}')
        graph[identifier] = dependencies
    visited, visiting = set(), set()
    def visit(node):
        require(node in graph and node not in visiting, f'Unknown or cyclic dependency: {node}')
        if node not in visited:
            visiting.add(node)
            for dep in graph[node]:
                visit(dep)
            visiting.remove(node)
            visited.add(node)
    for key in graph:
        visit(key)
    return len(graph)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--registry', type=Path, default=HERE / 'CAPABILITY-REGISTER.json')
    parser.add_argument('--tasks', type=Path, default=HERE / 'FORK-TASKS.json')
    args = parser.parse_args()
    try:
        rows, paths, revision = validate_registry(args.registry)
        tasks = validate_tasks(args.tasks)
    except (ValueError, KeyError, TypeError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'Validation failed: {exc}\n')
    print(f'{rows} operations, {paths} tracked paths at {revision[:8]}, {tasks} acyclic tasks.')