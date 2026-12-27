"""D03: deterministic interleavings on two real SQLite connections."""
from pathlib import Path
import sqlite3
import tempfile
import unittest

from rainymine.disk_model import DiskModel


class BeforeBegin:
    """Commit a second connection's edit at the first BEGIN IMMEDIATE seam."""

    def __init__(self, connection, action):
        self.connection = connection
        self.action = action
        self.fired = False

    def execute(self, sql, *args):
        if sql == 'BEGIN IMMEDIATE' and not self.fired:
            self.fired = True
            self.action()
        return self.connection.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self.connection, name)


class DiskHistoryConcurrencyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def create(self, name, mode='DELETE', counts=(2, 1, 1)):
        path = self.root / (name + '.rmdb')
        DiskModel.create(path, [500000, 5300000, 1000], list(counts),
                         [10, 10, 10], 'EPSG:32648', 'g/t', 2.7)
        with DiskModel(path) as store:
            self.assertEqual(store.db.execute(f'PRAGMA journal_mode={mode}').fetchone()[0].upper(), mode)
        return path

    @staticmethod
    def snapshot(store):
        db = store.db
        return (
            db.execute('SELECT * FROM blocks ORDER BY id').fetchall(),
            db.execute('SELECT * FROM metadata ORDER BY key').fetchall(),
            db.execute('SELECT * FROM revisions ORDER BY id').fetchall(),
            db.execute('SELECT * FROM changes ORDER BY revision,block_id').fetchall(),
        )

    def test_undo_uses_latest_revision_including_50k_disk_grid(self):
        for mode, counts in [('DELETE', (100, 100, 5)), ('WAL', (2, 1, 1))]:
            with self.subTest(journal=mode):
                path = self.create('undo-' + mode, mode, counts)
                with DiskModel(path) as undoer, DiskModel(path) as writer:
                    undoer.edit(0, 0.0, 2.5, 'Исэлдсэн')
                    rows_after_first = self.snapshot(undoer)[0]
                    after_second = []
                    def edit_second():
                        writer.edit(1, 1.25, 2.8, 'Хүдэр')
                        after_second.append(self.snapshot(writer))
                    undoer.db = BeforeBegin(undoer.db, edit_second)
                    self.assertTrue(undoer.undo())
                    self.assertTrue(undoer.db.fired)
                    self.assertEqual(self.snapshot(writer)[0], rows_after_first)
                    self.assertEqual(writer.meta['grade_unit'], 'g/t')
                    self.assertEqual(writer.db.execute(
                        "SELECT value FROM metadata WHERE key='cursor'").fetchone()[0], '1')
                    self.assertTrue(writer.undo(redo=True))
                    self.assertEqual(writer.db.execute(
                        'SELECT id,grade,density,domain FROM blocks WHERE id IN (0,1) ORDER BY id'
                    ).fetchall(), [(0, 0.0, 2.5, 'Исэлдсэн'), (1, 1.25, 2.8, 'Хүдэр')])
                    self.assertEqual(self.snapshot(writer), after_second[0])
                    self.assertFalse(undoer.db.in_transaction)
                with DiskModel(path) as reopened:
                    self.assertEqual(self.snapshot(reopened), after_second[0])
                    self.assertEqual(reopened.count(), counts[0]*counts[1]*counts[2])
                    self.assertEqual(reopened.db.execute('PRAGMA quick_check').fetchone()[0], 'ok')

    def test_redo_rechecks_branch_after_concurrent_edit(self):
        for mode in ('DELETE', 'WAL'):
            with self.subTest(journal=mode):
                path = self.create('redo-' + mode, mode)
                with DiskModel(path) as redoer, DiskModel(path) as writer:
                    redoer.edit(0, 0.0, 2.5, 'First')
                    redoer.edit(1, 1.25, 2.8, 'Discarded redo')
                    self.assertTrue(redoer.undo())
                    new_branch = []
                    def edit_branch():
                        writer.edit(0, 3.0, 2.6, 'New branch')
                        new_branch.append(self.snapshot(writer))
                    redoer.db = BeforeBegin(redoer.db, edit_branch)
                    self.assertFalse(redoer.undo(redo=True))
                    self.assertTrue(redoer.db.fired)
                    self.assertEqual(self.snapshot(writer), new_branch[0])
                    self.assertFalse(redoer.db.in_transaction)
                    self.assertTrue(writer.undo())  # no-op redo released its write lock
                    self.assertEqual(writer.db.execute(
                        'SELECT grade FROM blocks WHERE id=0').fetchone()[0], 0.0)

    def test_busy_writer_fails_without_mutation_then_can_retry(self):
        for mode in ('DELETE', 'WAL'):
            with self.subTest(journal=mode):
                path = self.create('busy-' + mode, mode)
                with DiskModel(path) as undoer, DiskModel(path) as writer:
                    writer.edit(0, 0.0, 2.5, 'Before')
                    before = self.snapshot(writer)
                    undoer.db.execute('PRAGMA busy_timeout=0')
                    writer.db.execute('BEGIN IMMEDIATE')
                    try:
                        with self.assertRaises(sqlite3.OperationalError):
                            undoer.undo()
                        self.assertFalse(undoer.db.in_transaction)
                        self.assertEqual(self.snapshot(undoer), before)
                        self.assertTrue(writer.db.in_transaction)
                    finally:
                        writer.db.rollback()
                    self.assertTrue(undoer.undo())
                    self.assertTrue(writer.undo(redo=True))
                    self.assertEqual(self.snapshot(writer), before)

    def test_failed_begin_does_not_roll_back_callers_transaction(self):
        path = self.create('caller-transaction')
        with DiskModel(path) as store:
            store.edit(0, 0.0, 2.5, 'Before')
            before = self.snapshot(store)
            store.db.execute('BEGIN IMMEDIATE')
            store.db.execute('UPDATE blocks SET grade=4.0 WHERE id=0')
            try:
                with self.assertRaises(sqlite3.OperationalError):
                    store.undo()
                self.assertTrue(store.db.in_transaction)
                self.assertEqual(store.db.execute(
                    'SELECT grade FROM blocks WHERE id=0').fetchone()[0], 4.0)
            finally:
                store.db.rollback()
            self.assertEqual(self.snapshot(store), before)
            self.assertTrue(store.undo())

    def test_failed_cursor_update_rolls_back_blocks_and_releases_lock(self):
        path = self.create('abort')
        with DiskModel(path) as undoer, DiskModel(path) as writer:
            writer.edit(0, 0.0, 2.5, 'Before')
            before = self.snapshot(writer)
            # Inject a real SQLite error after the block update.
            undoer.db.execute("""CREATE TEMP TRIGGER reject_cursor
                BEFORE UPDATE ON metadata WHEN NEW.key='cursor'
                BEGIN SELECT RAISE(ABORT,'injected cursor failure'); END""")
            with self.assertRaises(sqlite3.IntegrityError):
                undoer.undo()
            self.assertFalse(undoer.db.in_transaction)
            self.assertEqual(self.snapshot(writer), before)
            undoer.db.execute('DROP TRIGGER reject_cursor')
            self.assertTrue(writer.undo())
            self.assertTrue(undoer.undo(redo=True))
            self.assertEqual(self.snapshot(writer), before)

    def test_empty_history_releases_write_lock(self):
        path = self.create('empty')
        with DiskModel(path) as first, DiskModel(path) as second:
            self.assertFalse(first.undo())
            self.assertFalse(first.undo(redo=True))
            self.assertFalse(first.db.in_transaction)
            second.db.execute('PRAGMA busy_timeout=0')
            second.edit(0, 0.0, 2.5, None)
            self.assertTrue(first.undo())


if __name__ == '__main__':
    unittest.main()
