"""Offline tests. Each run keeps its small test files in a new private directory."""
from pathlib import Path
from unittest.mock import patch
import hashlib
import runpy
import tempfile
import sys
import unittest
import uuid

k = runpy.run_path(str(Path(__file__).with_name('kiwix-update.py')))
g = k['prepare'].__globals__
book = dict(category='devdocs', name='devdocs_en_python', max_mib=1, every_months=1)
old = 'devdocs_en_python_2026-09.zim'
new = 'devdocs_en_python_2026-10.zim'


def info(data):
    return len(data), hashlib.sha256(data).hexdigest()


parent = Path(tempfile.gettempdir())


class UpdateTests(unittest.TestCase):
    def setUp(self):
        mock_catalog = patch.dict(g, catalog=set)
        mock_catalog.start()
        self.addCleanup(mock_catalog.stop)
        self.root = parent / uuid.uuid4().hex
        self.root.mkdir(mode=0o700)
        for sub in ('.previous', '.verified', '.downloads'):
            (self.root / sub).mkdir()
        (self.root / old).write_bytes(b'old')
        self.temp = self.root / '.downloads/test.tmp'
        self.temp.write_bytes(b'new')

    def simulate(self, reload, target=new):
        def metadata(_, name):
            return info(b'new' if name == new else b'old')
        def restart(expected):
            for link in sorted(expected):
                reload(self.root / (link.split('/')[-1] + '.zim'))
        with patch.dict(g, newest=lambda _:target, public_info=metadata,
                        fetch=lambda *args:(self.temp, k["verify"](self.temp, info(b"new"))),
                        restart_and_wait=restart):
            item = k['prepare'](self.root, book)
            k['publish'](self.root, [item])

    def test_switch_and_exact_backup_paths(self):
        seen = []
        self.simulate(seen.append)
        self.assertEqual(seen, [self.root / new])
        self.assertEqual((self.root / '.previous' / old).read_bytes(), b'old')
        (self.root / 'personal.zim').write_bytes(b'private')
        (self.root / 'devdocs_en_python_2026-07.zim').write_bytes(b'manual')
        with patch.dict(g, public_info=lambda _, name, **kwargs:info(b'new' if name == new else b'old')):
            self.assertEqual(list(k['exclusions'](self.root, [book])),
                             [str(self.root / new), str(self.root / '.previous' / old)])
            with (self.root / new).open('ab') as f:
                f.write(b'changed')
            self.assertNotIn(str(self.root / new), k['exclusions'](self.root, [book]))
            self.assertEqual(list(k['exclusions'](self.root, [])), [])

    def test_rollback(self):
        def reload(path):
            if path.name == new:
                raise RuntimeError('bad catalog')
        with self.assertRaises(RuntimeError):
            self.simulate(reload)
        self.assertEqual((self.root / old).read_bytes(), b'old')
        self.assertFalse((self.root / new).exists())

    def test_bad_digest(self):
        with self.assertRaises(ValueError):
            k['verify'](self.temp, info(b'bad'))
        self.assertEqual((self.root / old).read_bytes(), b'old')

    def test_existing_file_is_never_replaced(self):
        with self.assertRaises(FileExistsError):
            k['move'](self.temp, self.root / old)
        self.assertEqual((self.root / old).read_bytes(), b'old')

    def test_no_downgrade(self):
        with self.assertRaises(ValueError):
            self.simulate(self.fail, target='devdocs_en_python_2026-08.zim')

    def test_no_restart_when_current(self):
        with patch.dict(g, catalog=lambda:{k['content'](self.root / old)}):
            self.simulate(self.fail, target=old)
        self.assertEqual(k['known'](self.root,self.root / old), info(b'old')[1])

    def test_delete_only_after_confirmed_load(self):
        events = []
        slot = self.root / '.previous/devdocs_en_python.zim'
        def loaded(path):
            self.assertEqual(slot.read_bytes(), b'old')
            self.assertEqual(path.read_bytes(), b'new')
            events.append(('loaded', path))
        def deleted(path):
            self.assertEqual(k['known'](self.root, self.root / new), info(b'new')[1])
            events.append(('deleted', path))
        with patch.dict(g, MANAGED_LIBRARY=self.root), patch.object(
                Path, 'unlink', autospec=True, side_effect=deleted):
            self.simulate(loaded)
        self.assertEqual(events, [('loaded', self.root / new), ('deleted', slot)])

    def test_failed_load_restores_without_deletion(self):
        def fail(path):
            if path.name == new:
                raise RuntimeError('failed load')
        with patch.dict(g, MANAGED_LIBRARY=self.root), patch.object(Path, 'unlink') as delete:
            with self.assertRaises(RuntimeError):
                self.simulate(fail)
            delete.assert_not_called()
        self.assertEqual((self.root / old).read_bytes(), b'old')

    def test_existing_slot_is_never_deleted(self):
        slot = self.root / '.previous/devdocs_en_python.zim'
        with slot.open('xb') as out:
            out.write(b'private')
        with patch.dict(g, MANAGED_LIBRARY=self.root), patch.object(Path, 'unlink') as delete:
            with self.assertRaises(FileExistsError):
                self.simulate(self.fail)
            delete.assert_not_called()
        self.assertEqual(slot.read_bytes(), b'private')

    def test_changed_previous_is_protected(self):
        def changed(_):
            with (self.root / '.previous/devdocs_en_python.zim').open('ab') as out:
                out.write(b'changed')
        with patch.dict(g, MANAGED_LIBRARY=self.root), patch.object(Path, 'unlink') as delete:
            with self.assertRaises(RuntimeError):
                self.simulate(changed)
            delete.assert_not_called()

    def test_changed_target_rolls_back(self):
        def changed(path):
            if path.name == new:
                with path.open('ab') as out:
                    out.write(b'changed')
        with patch.dict(g, MANAGED_LIBRARY=self.root), patch.object(Path, 'unlink') as delete:
            with self.assertRaises(RuntimeError):
                self.simulate(changed)
            delete.assert_not_called()
        self.assertEqual((self.root / old).read_bytes(), b'old')

    def test_fixed_production_paths(self):
        with patch.dict(g, MANAGED_LIBRARY=self.root):
            for name in ('wikipedia_en_all_maxi', 'wikipedia_zh_all_maxi'):
                cfg = dict(category='wikipedia', name=name)
                self.assertEqual(k['approved_previous'](self.root, cfg),
                                 self.root / '.previous' / (name + '.zim'))
            self.assertIsNone(k['approved_previous'](self.root, dict(book, name='private')))
            self.assertIsNone(k['approved_previous'](self.root.parent, book))

    def test_initial_install_never_deletes(self):
        with patch.dict(g, MANAGED_LIBRARY=self.root), patch.object(Path, 'unlink') as delete:
            k['move'](self.root / old, self.root / '.previous' / old)
            self.simulate(lambda _: None)
            delete.assert_not_called()
        self.assertTrue((self.root / '.previous' / old).is_file())

    def test_restart_only_kiwix_then_poll(self):
        with patch.object(g['subprocess'], 'run') as run, patch.object(
                g['time'], 'sleep') as sleep, patch.dict(g, catalog=unittest.mock.Mock(
                    side_effect=[set(), {'/content/book'}])):
            k['restart_and_wait']({'/content/book'})
            run.assert_called_once_with(['docker', 'compose', 'restart', 'kiwix'],
                                        cwd=k['PROJECT'], check=True)
            sleep.assert_called_once_with(2)

    def pair(self):
        other = dict(book, name='devdocs_en_docker')
        for cfg in (book, other):
            prior = self.root / (cfg['name'] + '_2026-09.zim')
            if not prior.exists():
                with prior.open('xb') as f:
                    f.write(b'old')
        def staged(_, cfg, name, expected):
            path = self.root / '.downloads' / (name + '.tmp')
            with path.open('xb') as f:
                f.write(b'new')
            return path, k['verify'](path, expected)
        with patch.dict(g, newest=lambda b:b['name'] + '_2026-10.zim',
                        public_info=lambda b,n:info(b'old' if '09.zim' in n else b'new'),
                        fetch=staged):
            return [k['prepare'](self.root, b) for b in (book, other)]

    def test_two_changes_one_restart_with_existing_book(self):
        seen = []
        with patch.dict(g, MANAGED_LIBRARY=self.root, catalog=lambda:{'/content/personal'},
                        restart_and_wait=seen.append), patch.object(Path, 'unlink') as delete:
            items = self.pair()
            delete.assert_not_called()
            self.assertTrue(all(i.old.exists() and not i.target.exists() for i in items))
            k['publish'](self.root, items)
            self.assertEqual(seen, [{'/content/personal'} | {k['content'](i.target) for i in items}])
            self.assertEqual(delete.call_count, 2)

    def test_two_changes_catalog_rollback(self):
        seen = []
        def reload(links):
            seen.append(links)
            if len(seen) == 1:
                raise RuntimeError('one book failed')
        with patch.dict(g, MANAGED_LIBRARY=self.root, restart_and_wait=reload), patch.object(Path, 'unlink') as delete:
            items = self.pair()
            before = {k['content'](i.old) for i in items}
            with patch.dict(g, catalog=lambda:before), self.assertRaises(RuntimeError):
                k['publish'](self.root, items)
            self.assertEqual(seen, [{k['content'](i.target) for i in items}, before])
            self.assertTrue(all(i.old.read_bytes() == b'old' and i.temp.is_file()
                                and not i.target.exists() for i in items))
            delete.assert_not_called()

    def test_mid_batch_move_failure(self):
        items = self.pair()
        def fail(src, dst):
            if dst == items[1].target:
                raise OSError('disk error')
            k['move'](src, dst)
        with patch.dict(g, catalog=set, move=fail, restart_and_wait=self.fail), self.assertRaises(OSError):
            k['publish'](self.root, items)
        self.assertTrue(all(i.old.is_file() and i.temp.is_file() and not i.target.exists() for i in items))

    def test_late_tamper_prevents_entire_switch(self):
        items = self.pair()
        with items[-1].temp.open('ab') as f:
            f.write(b'changed')
        with patch.dict(g, restart_and_wait=self.fail), self.assertRaises(RuntimeError):
            k['publish'](self.root, items)
        self.assertTrue(all(i.old.is_file() for i in items))

    def test_partial_failure_reports_error_but_installs_verified(self):
        items = self.pair()
        def stage(_, cfg, check):
            if cfg == book:
                raise ValueError('test checksum failure')
            return items[1]
        seen = []
        with patch.dict(g, prepare=stage, catalog=set, restart_and_wait=seen.append):
            self.assertEqual(k['batch'](self.root, [i.book for i in items]), 1)
        self.assertEqual(seen, [{k['content'](items[1].target)}])
        self.assertTrue(items[0].old.is_file())
        self.assertTrue(items[1].target.is_file())

    def test_check_never_publishes(self):
        with patch.dict(g, newest=lambda _:new, public_info=lambda *_:info(b'new'),
                        fetch=self.fail, publish=self.fail):
            self.assertEqual(k['batch'](self.root, [book], check=True), 0)

    def test_resume_after_interruption(self):
        attempts = []
        def download(cmd, stdout):
            attempts.append(cmd)
            if len(attempts) == 1:
                stdout.write(b'n')
                stdout.flush()
                return g['subprocess'].CompletedProcess(cmd, 18)
            self.assertEqual(cmd[cmd.index('--continue-at') + 1], '1')
            stdout.write(b'ew')
            stdout.flush()
            return g['subprocess'].CompletedProcess(cmd, 0)
        with patch.object(g['subprocess'], 'run', download), patch.object(g['time'], 'sleep'):
            result, stamp = k['fetch'](self.root, book, new, info(b'new'))
            self.assertEqual(result.read_bytes(), b'new')
            self.assertEqual(stamp, k['signature'](result))

    def test_exact_series(self):
        listing = (f'<a href="{old}"> <a href="{new}"> '
                   '<a href="devdocs_en_python_other_2027-01.zim">')
        with patch.dict(g, metadata=lambda _:listing.encode()):
            self.assertEqual(k['newest'](book), new)


if __name__ == '__main__':
    if len(sys.argv) > 1 and not sys.argv[1].startswith('-'):
        parent = Path(sys.argv.pop(1)).resolve()
    unittest.main()
