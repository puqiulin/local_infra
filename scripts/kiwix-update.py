#!/usr/bin/env python3
"""Manage explicitly subscribed Kiwix books. Retire approved old editions after a verified switch."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from threading import Lock
import ctypes
import datetime
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time
import uuid
from xml.etree import ElementTree

import yaml

PROJECT = Path(__file__).resolve().parents[1]
CONFIG = PROJECT / 'kiwix/subscriptions.yml'
BASE = 'https://lb.download.kiwix.org/zim'
CURL = ['curl', '-q', '-fsSL', '--proto', '=https', '--connect-timeout', '12',
        '--max-redirs', '8']
MIB = 1024 * 1024
MANAGED_LIBRARY = Path('/srv/appdata/kiwix')
MANAGED_SERIES = {
    ('devdocs', 'devdocs_en_python'),
    ('wikipedia', 'wikipedia_zh_all_maxi'),
    ('wikipedia', 'wikipedia_en_all_maxi'),
    ('devdocs', 'devdocs_en_docker'),
    ('devdocs', 'devdocs_en_kubernetes'),
    ('devdocs', 'devdocs_en_nginx'),
    ('devdocs', 'devdocs_en_bash'),
    ('devdocs', 'devdocs_en_git'),
    ('devdocs', 'devdocs_en_go'),
    ('devdocs', 'devdocs_en_postgresql'),
    ('devdocs', 'devdocs_en_redis'),
    ('devdocs', 'devdocs_en_sqlite'),
    ('devdocs', 'devdocs_en_javascript'),
    ('devdocs', 'devdocs_en_rust'),
    ('devdocs', 'devdocs_en_ansible'),
    ('devdocs', 'devdocs_en_http'),
    ('other', 'archlinux_en_all_maxi'),
    ('other', 'alpinelinux_en_all_maxi'),
    ('stack_exchange', 'devops.stackexchange.com_en_all'),
    ('stack_exchange', 'networkengineering.stackexchange.com_en_all'),
    ('stack_exchange', 'security.stackexchange.com_en_all'),
    ('stack_exchange', 'dba.stackexchange.com_en_all'),
    ('stack_exchange', 'unix.stackexchange.com_en_all'),
    ('stack_exchange', 'serverfault.com_en_all'),
    ('stack_exchange', 'askubuntu.com_en_all'),
    ('stack_exchange', 'superuser.com_en_all'),
    ('stack_exchange', 'ell.stackexchange.com_en_all'),
    ('stack_exchange', 'english.stackexchange.com_en_all'),
    ('wikivoyage', 'wikivoyage_zh_all_maxi'),
    ('wikivoyage', 'wikivoyage_en_all_maxi'),
    ('wikibooks', 'wikibooks_zh_all_maxi'),
    ('wikibooks', 'wikibooks_en_all_maxi'),
    ('ifixit', 'ifixit_zh_all'),
    ('ifixit', 'ifixit_en_all'),
    ('wiktionary', 'wiktionary_zh_all_nopic'),
    ('wiktionary', 'wiktionary_en_all_nopic'),
    ('gutenberg', 'gutenberg_zh_all'),
    ('stack_exchange', 'stackoverflow.com_en_all'),
}
DOWNLOAD_URLS = {}


def library_path():
    for line in (PROJECT / '.env').read_text().splitlines():
        key, _, value = line.partition('=')
        if key.strip() == 'DATA_ROOT':
            root = value.strip().strip('"').strip("'")
            if root:
                if not Path(root).is_absolute():
                    raise ValueError('DATA_ROOT must be absolute')
                return Path(root) / 'kiwix'
    return Path('/srv/appdata/kiwix')


def subscriptions():
    books = yaml.safe_load(CONFIG.read_text())['books']
    seen = set()
    for book in books:
        for key in ('category', 'name'):
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]*', book[key]):
                raise ValueError('Invalid subscription ' + key)
        if book['name'] in seen or book['every_months'] not in (1, 3, 6, 12):
            raise ValueError('Duplicate series or invalid schedule')
        if type(book['max_mib']) is not int or book['max_mib'] <= 0:
            raise ValueError('Invalid size limit')
        seen.add(book['name'])
    return books


def filename_pattern(book):
    return re.escape(book['name']) + r'_[0-9]{4}-(?:0[1-9]|1[0-2])\.zim'


def metadata(url):
    return subprocess.check_output(CURL + ['--max-time', '45', '--retry', '16', '--retry-delay', '2',
                                          '--max-filesize', str(16*MIB), url])


@cache
def category_index(category):
    return metadata(f"{BASE}/{category}/").decode()


def newest(book):
    index = category_index(book['category'])
    matches = re.findall(r'href="(' + filename_pattern(book) + ')"', index)
    if not matches:
        raise ValueError('No matching dated Kiwix edition')
    return max(matches)


def public_info(book, name, quick=False):
    if not re.fullmatch(filename_pattern(book), name):
        raise ValueError('Unexpected archive name')
    url = f"{BASE}/{book['category']}/{name}"
    meta = url + '.meta4'
    if quick:
        raw = subprocess.check_output(CURL + ['--max-time', '10', '--retry', '1',
                                               '--max-filesize', str(16*MIB), meta])
    else:
        raw = metadata(meta)
    root = ElementTree.fromstring(raw)
    entry = root.find('{*}file')
    if entry is None or entry.get('name') != name or entry.find('{*}url') is None:
        raise ValueError('No published Kiwix mirror for ' + name)
    sha = entry.findtext('{*}hash[@type="sha-256"]', '')
    size = int(entry.findtext('{*}size', '0'))
    if size <= 0 or not re.fullmatch('[0-9a-f]{64}', sha):
        raise ValueError('Missing public size or SHA-256')
    mirrors = [url.text for url in entry.findall('{*}url')
               if url.text and url.text.startswith('https://') and url.text.endswith('/' + name)]
    DOWNLOAD_URLS[name] = sorted(mirrors, key=lambda u: not u.startswith('https://ny.mirror.driftle.ss/'))
    return size, sha


def signature(path):
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
        raise ValueError('Expected a regular, unshared file')
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def verify(path, expected):
    before = signature(path)
    if before[2] != expected[0]:
        raise ValueError('Size mismatch for ' + path.name)
    with path.open('rb') as stream:
        sha = hashlib.file_digest(stream, 'sha256').hexdigest()
    if sha != expected[1] or signature(path) != before:
        raise ValueError('Checksum mismatch or file changed during verification')
    return before


def receipt(library, path):
    # Content changes, replacements and edits to metadata invalidate the receipt.
    key = str((path.name, signature(path))).encode()
    return library / '.verified' / hashlib.sha256(key).hexdigest()


def remember(library, path, sha):
    proof = receipt(library, path)
    if proof.exists():
        if proof.read_text().strip() != sha:
            raise ValueError('Conflicting checksum receipt')
        return
    with proof.open('x') as out:
        out.write(sha + '\n')


def known(library, path):
    proof = receipt(library, path)
    if proof.is_file() and not proof.is_symlink():
        sha = proof.read_text().strip()
        if re.fullmatch('[0-9a-f]{64}', sha):
            return sha
    return None


def move(src, dst):
    # Linux renameat2 with RENAME_NOREPLACE. Never overwrite a local file.
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    if rename(-100, os.fsencode(src), -100, os.fsencode(dst), 1):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(dst))


_space_lock = Lock()
_reserved = 0


def fetch(library, book, name, info):
    global _reserved
    size = info[0]
    if size > book['max_mib'] * MIB:
        raise ValueError('Update exceeds max_mib')
    with _space_lock:
        if shutil.disk_usage(library).free < _reserved + size + 1024*MIB:
            raise ValueError('Keep at least 1 GiB free after concurrent downloads')
        _reserved += size
    try:
        return download(library, name, book, info)
    finally:
        with _space_lock:
            _reserved -= size


def download(library, name, book, info):
    size = info[0]
    temp = library / '.downloads' / (name + '.' + uuid.uuid4().hex + '.tmp')
    mirrors = DOWNLOAD_URLS.get(name, []) + [f"{BASE}/{book['category']}/{name}"]
    with temp.open('xb') as out:
        for attempt in range(24):
            offset = out.tell()
            url = mirrors[attempt % len(mirrors)]
            print(f'{name}: fetching from {url} at byte {offset}', flush=True)
            cmd = CURL + ['--max-filesize', str(size), '--max-time', '86400',
                          '--speed-limit', '1024', '--speed-time', '180']
            if offset:
                cmd.extend(['--continue-at', str(offset)])
            result = subprocess.run(cmd + [url], stdout=out)
            out.flush()
            if out.tell() >= size:
                break
            if attempt == 23:
                raise RuntimeError(f'Incomplete download after 24 tries (curl {result.returncode})')
            time.sleep(min(attempt + 1, 10))
        os.fsync(out.fileno())
    return temp, verify(temp, info)


def catalog():
    xml = subprocess.check_output(['curl', '-qfsS', '--noproxy', '*', '--max-time',
          '5', 'http://127.0.0.1:8080/catalog/v2/entries?count=-1'])
    return {link.get('href') for link in ElementTree.fromstring(xml).iterfind('.//{*}link')}


def content(path):
    return '/content/' + path.stem


def restart_and_wait(expected):
    subprocess.run(['docker', 'compose', 'restart', 'kiwix'], cwd=PROJECT, check=True)
    missing = expected
    for _ in range(45):
        try:
            missing = expected - catalog()
            if not missing:
                return
        except (subprocess.CalledProcessError, ElementTree.ParseError):
            pass
        time.sleep(2)
    raise RuntimeError(f'Kiwix catalog incomplete: {sorted(missing)}')


def approved_previous(library, book):
    # Approval is restricted to exact category, series and library paths.
    if library != MANAGED_LIBRARY or library.resolve() != library:
        return None
    if (book['category'], book['name']) not in MANAGED_SERIES:
        return None
    previous = library / '.previous'
    if previous.resolve() != previous:
        raise ValueError('Refusing a linked previous directory')
    return previous / (book['name'] + '.zim')


def retire_previous(library, book, active, previous, old_stamp, active_sha):
    if (previous != approved_previous(library, book)
            or known(library, active) != active_sha
            or signature(previous) != old_stamp):
        raise RuntimeError('Refusing to delete an unexpected or changed edition')
    previous.unlink()
    print('Deleted superseded edition:', previous, flush=True)


@dataclass
class Edition:
    book: dict
    target: Path
    sha: str
    old: Path | None = None
    previous: Path | None = None
    old_sha: str | None = None
    old_sig: tuple | None = None
    temp: Path | None = None
    verified: tuple | None = None
    old_stamp: tuple | None = None
    installed: tuple | None = None


def local_editions(library, book):
    return [p for p in library.iterdir() if re.fullmatch(filename_pattern(book), p.name)]


def prepare(library, book, check=False):
    name = newest(book)
    current = local_editions(library, book)
    if len(current) > 1:
        raise ValueError('Multiple local editions. Refusing to choose one automatically.')
    old = current[0] if current else None
    if old and old.name > name:
        raise ValueError('Local edition is newer. Refusing to downgrade.')
    info = public_info(book, name)
    target = library / name
    print(f"{name} ({info[0]} bytes):", 'current' if old == target else 'available', flush=True)
    if check:
        return
    item = Edition(book, target, info[1], old)
    if old == target:
        item.verified = verify(target, info)
        return item
    if old:
        item.old_sig = signature(old)
        item.old_sha = known(library, old)
        if not item.old_sha:
            prior = public_info(book, old.name)
            verify(old, prior)
            item.old_sha = prior[1]
        item.previous = approved_previous(library, book) or (library / '.previous' / old.name)
        if os.path.lexists(item.previous):
            raise FileExistsError(item.previous)
    item.temp, item.verified = fetch(library, book, name, info)
    print('Verified download:', name, flush=True)
    return item


def publish(library, items):
    if not items:
        return
    # Recheck the entire plan under the library lock before moving any file.
    for item in items:
        if local_editions(library, item.book) != ([item.old] if item.old else []):
            raise RuntimeError(f'Library changed for {item.target.name}')
        if signature(item.temp or item.target) != item.verified:
            raise RuntimeError('Verified file changed before installation')
        if item.previous:
            if signature(item.old) != item.old_sig or os.path.lexists(item.previous):
                raise RuntimeError('Old edition changed or rollback path occupied')
    before = {href for href in catalog() if href and href.startswith('/content/')}
    expected = (before - {content(i.old) for i in items if i.previous}) | {
        content(i.target) for i in items}
    restart = False
    moved = []
    try:
        for item in items:
            if not item.temp:
                item.installed = item.verified
                continue
            if item.previous:
                move(item.old, item.previous)
                moved.append((item.previous, item.old))
                item.old_stamp = signature(item.previous)
                if item.old_stamp[:4] != item.old_sig[:4]:
                    raise RuntimeError('Old edition changed during the move')
            move(item.temp, item.target)
            moved.append((item.target, item.temp))
            item.installed = signature(item.target)
            if item.installed[:4] != item.verified[:4]:
                raise RuntimeError('Download changed during the move')
        if moved or not expected.issubset(before):
            restart = True
            restart_and_wait(expected)
        for item in items:
            if signature(item.target) != item.installed:
                raise RuntimeError('Installed edition changed while loading')
            if item.previous and signature(item.previous) != item.old_stamp:
                raise RuntimeError('Previous edition changed while loading')
        for item in items:
            remember(library, item.target, item.sha)
            if item.previous and not approved_previous(library, item.book):
                remember(library, item.previous, item.old_sha)
    except Exception as cause:
        errors = []
        for src, dst in reversed(moved):
            try:
                move(src, dst)
            except Exception as exc:
                errors.append(str(exc))
        if restart:
            try:
                restart_and_wait(before)
            except Exception as exc:
                errors.append(str(exc))
        for item in items:
            if item.old_stamp and item.old.is_file() and signature(item.old)[:4] == item.old_sig[:4]:
                remember(library, item.old, item.old_sha)
        if errors:
            raise RuntimeError(f'Incomplete rollback: {errors}') from cause
        raise

    # From here all books are live. Never roll back after retirement has begun.
    for item in items:
        if item.previous and approved_previous(library, item.book):
            retire_previous(library, item.book, item.target, item.previous,
                            item.old_stamp, item.sha)
    print(f'Catalog confirmed for {len(items)} subscriptions, {len([i for i in items if i.temp])} installed', flush=True)


def exclusion(library, book, path):
    try:
        stamp = signature(path)
        sha = known(library, path)
        if sha and public_info(book, path.name, quick=True) == (stamp[2], sha):
            if signature(path) == stamp:
                return str(path)
    except (OSError, ValueError, subprocess.SubprocessError, ElementTree.ParseError) as exc:
        print(f'Keeping {path.name} in backup: {exc}', file=sys.stderr)


def exclusions(library, books):
    # Bound mirror checks to fit the backup script's 180 second limit.
    if not re.fullmatch(r'/[A-Za-z0-9._+/-]+', str(library)):
        raise ValueError('Unsafe Restic path')
    if (library / '.verified').is_symlink():
        raise ValueError('Refusing a linked verification directory')
    with ThreadPoolExecutor(max_workers=8) as pool:
        checks = []
        for directory in (library, library / '.previous'):
            if not directory.is_dir() or directory.is_symlink():
                continue
            for path in sorted(directory.iterdir()):
                for book in books:
                    if re.fullmatch(filename_pattern(book), path.name):
                        checks.append(pool.submit(exclusion, library, book, path))
                        break
        for future in checks:
            path = future.result()
            if path:
                yield path


def batch(library, books, check=False):
    items = []
    failures = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {pool.submit(prepare, library, b, check): b for b in books}
        for job in as_completed(jobs):
            book = jobs[job]
            try:
                item = job.result()
                if item:
                    items.append(item)
            except Exception as exc:
                failures.append(book['name'])
                print(f"{book['name']}: {exc}", file=sys.stderr)
    if not check and items:
        print(f'Waiting for library lock to publish {len(items)} editions', flush=True)
        with locked(library, fcntl.LOCK_EX):
            publish(library, items)
    if failures:
        print('Failed subscriptions:', ', '.join(failures), file=sys.stderr)
    return int(bool(failures))


@contextmanager
def locked(directory, flags):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, flags)
        yield
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--scheduled', action='store_true', help='respect calendar intervals')
    mode.add_argument('--check', action='store_true', help='show editions without changes')
    mode.add_argument('--backup-excludes', action='store_true', help='print verified public paths')
    mode.add_argument('--only', nargs='+', help='update only these subscribed series')
    args = parser.parse_args()
    os.umask(0o077)
    books = subscriptions()
    library = library_path()
    if library.is_symlink():
        raise ValueError('Library must be a real directory')
    if args.backup_excludes:
        with locked(library, fcntl.LOCK_SH | fcntl.LOCK_NB):
            for path in exclusions(library, books):
                print(path)
        return 0
    if args.check:
        return batch(library, books, check=True)
    if args.only:
        missing = set(args.only) - {b['name'] for b in books}
        if missing:
            parser.error(f'Unknown subscriptions: {sorted(missing)}')
        books = [b for b in books if b['name'] in args.only]
    if args.scheduled:
        month = datetime.date.today().month
        books = [b for b in books if (month-1) % b['every_months'] == 0]
    for name in ('.downloads', '.previous', '.verified'):
        directory = library / name
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink():
            raise ValueError('Refusing a linked work directory')
    # Serialize staging, but leave the live library available to backup readers.
    with locked(library / '.downloads', fcntl.LOCK_EX | fcntl.LOCK_NB):
        return batch(library, books)


if __name__ == '__main__':
    sys.exit(main())
