"""Regression for a linked .rmdb backup with live WAL and a pinned read view."""
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from rainymine.core import Project
from rainymine.disk_model import DiskModel
from rainymine.project_pack import export_project_pack, import_project_pack


class LinkedSnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        # URI escaping matters for both POSIX and Windows paths.
        self.db = self.root / 'Уурхай #1.rmdb'
        self.pack = self.root / 'backup.rmpack'
        self.project = Project(name='Уурхай', crs_code='EPSG:32648', grade_unit='ppm')
        self.project.workspace['disk_block_stores'] = [str(self.db)]

    def create(self, counts=(2, 1, 1)):
        DiskModel.create(self.db, [500000, 5300000, 1000], list(counts),
                         [10, 10, 5], 'EPSG:32648', 'ppm', 2.7)

    def test_50000_live_wal_snapshot_pins_history_during_commit(self):
        self.create((100, 100, 5))
        with DiskModel(self.db) as writer:
            self.assertEqual(writer.db.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
            writer.db.execute('PRAGMA wal_autocheckpoint=0')
            writer.edit(0, 0, 2.7, 'хүдэр')
            writer.edit(1, 2, 2.8, 'ore')
            self.assertTrue(writer.undo())
            # Pinned snapshot must include committed WAL (grade zero, cursor,
            # redo row), but not the next transaction, committed mid-backup.
            revision = writer._begin('Concurrent edit', 'WHERE id=?', (2,))
            writer.db.execute('UPDATE blocks SET grade=9 WHERE id=2')
            wal = Path(str(self.db)+'-wal')
            self.assertTrue(wal.stat().st_size > 0)
            main_digest = hashlib.sha256(self.db.read_bytes()).hexdigest()
            committed = False

            def cancel():
                nonlocal committed
                if not committed and any(self.root.glob('*/stores/0.rmdb')):
                    writer._finish(revision)
                    committed = True
                return False

            manifest = export_project_pack(self.pack, self.project, cancel)
            self.assertTrue(committed, 'writer must commit inside snapshot progress callback')
            self.assertEqual(writer.db.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
            self.assertEqual(writer.db.execute('SELECT grade FROM blocks WHERE id=2').fetchone()[0], 9)
            # The backup must not checkpoint/replace the live main file.
            self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(), main_digest)
            self.assertEqual(self.project.workspace['disk_block_stores'], [str(self.db)])
            self.assertEqual(set(manifest['files']), {'project.rmine', 'stores/0.rmdb'})
            with zipfile.ZipFile(self.pack) as archive:
                self.assertEqual(set(archive.namelist()), {'manifest.json', 'project.rmine', 'stores/0.rmdb'})
            restored, _, _ = import_project_pack(self.pack, self.root/'restored')
            restored_path = Path(restored.workspace['disk_block_stores'][0])
            with DiskModel(restored_path, read_only=True) as reader:
                self.assertEqual(reader.count(), 50000)
                self.assertEqual(reader.db.execute('PRAGMA journal_mode').fetchone()[0], 'delete')
                self.assertEqual(reader.db.execute('SELECT id,grade,density,domain FROM blocks WHERE id<3 ORDER BY id').fetchall(),
                                 [(0, 0., 2.7, 'хүдэр'), (1, None, 2.7, None), (2, None, 2.7, None)])
                self.assertEqual(reader.db.execute('SELECT value FROM metadata WHERE key="cursor"').fetchone()[0], '1')
                self.assertEqual(reader.db.execute('PRAGMA quick_check').fetchone()[0], 'ok')
                with self.assertRaises(sqlite3.OperationalError):
                    reader.db.execute('UPDATE blocks SET grade=7 WHERE id=0')
            self.assertFalse(Path(str(restored_path)+'-wal').exists())
            self.assertFalse(Path(str(restored_path)+'-shm').exists())
            with DiskModel(restored_path) as store:
                self.assertTrue(store.undo(redo=True))
                self.assertEqual(store.db.execute('SELECT grade,density,domain FROM blocks WHERE id=1').fetchone(), (2., 2.8, 'ore'))
                self.assertTrue(store.undo())
                self.assertEqual(store.db.execute('SELECT grade FROM blocks WHERE id=1').fetchone()[0], None)

    def test_source_removed_between_check_and_open_is_not_recreated(self):
        self.create()
        self.pack.write_bytes(b'previous archive')
        connect = sqlite3.connect

        def remove_before_connect(*args, **kwargs):
            self.db.unlink()
            return connect(*args, **kwargs)

        with patch('rainymine.disk_model.sqlite3.connect', side_effect=remove_before_connect):
            with self.assertRaises(sqlite3.OperationalError):
                export_project_pack(self.pack, self.project)
        self.assertFalse(self.db.exists())
        self.assertEqual(self.pack.read_bytes(), b'previous archive')
        self.assertFalse(list(self.root.glob('.rainymine-pack-*')))

    def test_cancel_during_copy_preserves_old_pack_and_source(self):
        self.create((100, 100, 5))
        self.pack.write_bytes(b'previous archive')
        digest = hashlib.sha256(self.db.read_bytes()).hexdigest()
        with self.assertRaises(RuntimeError):
            export_project_pack(self.pack, self.project,
                                lambda: any(self.root.glob('*/stores/0.rmdb')))
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(), digest)
        self.assertEqual(self.pack.read_bytes(), b'previous archive')
        self.assertEqual(set(self.root.iterdir()), {self.pack,self.db})

    def test_committed_wal_pages_count_towards_pack_budget_before_copy(self):
        self.create()
        self.pack.write_bytes(b'previous archive')
        with DiskModel(self.db) as writer:
            writer.db.execute('PRAGMA journal_mode=WAL')
            writer.db.execute('PRAGMA wal_autocheckpoint=0')
            writer.db.execute('INSERT INTO metadata VALUES(?,?)', ('large', 'x'*500000))
            writer.db.commit()
            # Main file still fits, but the pinned SQLite view is much larger.
            budget = self.db.stat().st_size + 4096
            self.assertGreater(writer.db.execute('PRAGMA page_count').fetchone()[0] *
                               writer.db.execute('PRAGMA page_size').fetchone()[0], budget)
            with patch('rainymine.project_pack.MAX_PACK_BYTES', budget), \
                    patch('rainymine.project_pack.sqlite3.connect', wraps=sqlite3.connect) as connect:
                with self.assertRaisesRegex(ValueError,'5 GB'):
                    export_project_pack(self.pack,self.project)
            # Source RO connection only: destination not opened.
            self.assertEqual(connect.call_count,1)
            self.assertTrue(connect.call_args.kwargs['uri'])
            self.assertEqual(self.pack.read_bytes(), b'previous archive')

    def test_quick_check_alone_does_not_accept_broken_history(self):
        self.create()
        self.pack.write_bytes(b'previous archive')
        with DiskModel(self.db) as store:
            store.db.execute('DROP TABLE changes')
            store.db.commit()
            self.assertEqual(store.db.execute('PRAGMA quick_check').fetchone()[0], 'ok')
        with self.assertRaisesRegex(ValueError,'revision cursor'):
            export_project_pack(self.pack, self.project)
        self.assertEqual(self.pack.read_bytes(), b'previous archive')

    def test_rehashed_pack_with_missing_cursor_is_not_restored(self):
        self.create()
        export_project_pack(self.pack, self.project)
        with zipfile.ZipFile(self.pack) as archive:
            entries = {name: archive.read(name) for name in archive.namelist()}
        bad_store = self.root/'bad.rmdb'
        bad_store.write_bytes(entries['stores/0.rmdb'])
        with DiskModel(bad_store) as store:
            store.db.execute('DELETE FROM metadata WHERE key="cursor"')
            store.db.commit()
            self.assertEqual(store.db.execute('PRAGMA quick_check').fetchone()[0], 'ok')
        data = bad_store.read_bytes()
        entries['stores/0.rmdb'] = data
        manifest = json.loads(entries['manifest.json'])
        manifest['files']['stores/0.rmdb'] = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
        entries['manifest.json'] = json.dumps(manifest).encode()
        with zipfile.ZipFile(self.pack, 'w') as archive:
            for name, data in entries.items():
                archive.writestr(name, data)
        dest = self.root/'restored'
        with self.assertRaisesRegex(ValueError,'revision cursor'):
            import_project_pack(self.pack, dest)
        self.assertFalse(dest.exists())
        self.assertFalse(list(self.root.glob('.rainymine-restore-*')))


if __name__ == '__main__':
    unittest.main()
