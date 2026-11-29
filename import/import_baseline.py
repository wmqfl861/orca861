"""Rebuild the exact Orca861 1.4.214-orca861.3 snapshot from pinned upstream + 104-file overlay.
Usage: run in a clone of wmqfl861/orca861 while its import files exist on main.
Without --push, only creates and verifies a local commit. With --push, fast-forward main.
No checkout of upstream or changes to user files; never force-pushes or changes installed software.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import PurePosixPath
import subprocess
import tempfile
import zipfile

BASE = 'baf113613eadedae10107b03ee54971b5ea5d4f6'
BASE_TREE = '66b0b3136293a9bf75620b5f1e0b682460404003'
EXPECTED = 'ba4c892229d3a9de0983da93e53ffe888b9ef36c'
ARCHIVE = '4d882da081a2cd4737c420c739eee9c61ab0d0e7aa31c5b63fd02505d2ca67fd'
REPO = 'wmqfl861/orca861'
OVERLAY_PATH = 'import/orca861-custom-overlay.zip'
MANIFEST_PATH = 'import/orca861-overlay-manifest.json'


def git(*args, data=None, env=None):
    p = subprocess.run(['git', *args], input=data, stdout=subprocess.PIPE,
                       env=env, check=True)
    return p.stdout


def text(*args, env=None):
    return git(*args, env=env).decode('utf-8').strip()


def blob_sha(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


def rebuild(base, archive, manifest, expected_tree, expected_files):
    if manifest['deleted']:
        raise ValueError('This import requires an overlay without deletions')
    if hashlib.sha256(archive).hexdigest() != manifest['archive_sha256']:
        raise ValueError('Overlay ZIP checksum mismatch')
    with tempfile.TemporaryDirectory(prefix='orca861-index-') as directory:
        env = os.environ.copy()
        env['GIT_INDEX_FILE'] = os.path.join(directory, 'index')
        git('read-tree', base, env=env)
        records = []
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            if z.namelist() != sorted(manifest['files']):
                raise ValueError('Unexpected or duplicate ZIP paths')
            for name, meta in manifest['files'].items():
                path = PurePosixPath(name)
                if (path.is_absolute() or '..' in path.parts or '.git' in path.parts or '\\' in name
                        or meta['mode'] not in ('100644', '100755')):
                    raise ValueError('Unsafe entry: ' + name)
                data = z.read(name)
                if len(data) != meta['size'] or blob_sha(data) != meta['sha']:
                    raise ValueError('Blob mismatch: ' + name)
                actual = git('hash-object', '-w', '--stdin', data=data, env=env).decode().strip()
                if actual != meta['sha']:
                    raise ValueError('Git blob mismatch: ' + name)
                records.append(f"{meta['mode']} {actual}\t{name}".encode('utf-8') + b'\0')
        git('update-index', '-z', '--index-info', data=b''.join(records), env=env)
        tree = text('write-tree', env=env)
        if tree != expected_tree:
            raise ValueError(f'Tree mismatch: {tree}; expected {expected_tree}')
        count = len([p for p in git('ls-tree', '-r', '-z', '--name-only', tree, env=env).split(b'\0') if p])
        if count != expected_files:
            raise ValueError(f'File count mismatch: {count}; expected {expected_files}')
        return tree, count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--push', action='store_true')
    parser.add_argument('--expected-head', help='Require main to still be this commit')
    args = parser.parse_args()
    origin = text('remote', 'get-url', 'origin')
    accepted = {'https://github.com/' + REPO, 'https://github.com/' + REPO + '.git',
                'git@github.com:' + REPO + '.git', 'ssh://git@github.com/' + REPO + '.git'}
    if origin not in accepted:
        raise ValueError('Wrong destination repository; refusing to import')
    git('fetch', '--no-tags', '--depth=1', 'origin', 'refs/heads/main')
    parent = text('rev-parse', 'FETCH_HEAD')
    if args.expected_head and args.expected_head != parent:
        raise ValueError('main has changed; refusing stale import')
    if text('rev-parse', parent + '^{tree}') == EXPECTED:
        print('Already imported:', parent)
        return
    archive = git('show', parent + ':' + OVERLAY_PATH)
    manifest = json.loads(git('show', parent + ':' + MANIFEST_PATH))
    if (manifest['upstream_commit'] != BASE or manifest['upstream_tree'] != BASE_TREE
            or manifest['expected_tree'] != EXPECTED or manifest['expected_files'] != 37824
            or manifest['archive_sha256'] != ARCHIVE or len(manifest['files']) != 104):
        raise ValueError('Manifest does not match pinned import')
    print('Fetching pinned public upstream snapshot', BASE, flush=True)
    git('fetch', '--no-tags', '--depth=1', 'https://github.com/stablyai/orca.git', BASE)
    if text('rev-parse', 'FETCH_HEAD') != BASE or text('rev-parse', BASE + '^{tree}') != BASE_TREE:
        raise ValueError('Upstream commit/tree mismatch')
    tree, count = rebuild(BASE, archive, manifest, EXPECTED, 37824)
    print('VERIFIED tree', tree, 'files', count, flush=True)
    commit = text('-c', 'user.name=Orca861 import', '-c', 'user.email=orca861-import@users.noreply.github.com',
                  'commit-tree', tree, '-p', parent, '-m',
                  'Import verified Orca861 1.4.214-orca861.3 source snapshot\n\nUpstream baseline: ' + BASE +
                  '\nArchive snapshot: 37824 files, exact Git tree ' + EXPECTED)
    print('Verified local commit', commit, flush=True)
    if args.push:
        git('push', 'origin', commit + ':refs/heads/main')
        result = text('ls-remote', 'origin', 'refs/heads/main').split()
        if not result or result[0] != commit:
            raise ValueError('Remote HEAD did not match imported commit')
        print('PUSH_VERIFIED', commit, tree, count, flush=True)
    else:
        print('Dry run only. Add --push to publish the verified snapshot.')


if __name__ == '__main__':
    main()
