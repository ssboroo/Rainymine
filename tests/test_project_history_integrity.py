"""Deterministic D03 recovery/history regressions; no real-deposit data."""
from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
import zlib
from unittest.mock import patch

from rainymine.core import Project, load_project, save_project
from rainymine.data_tools import History
from rainymine.recovery import RecoveryStore


class HistoryAtomicityTests(unittest.TestCase):
    def prepared(self, operation):
        history = History()
        a, b, c = (Project(name=name) for name in ('A', 'B', 'C'))
        history.apply(a, b, 'first')
        history.apply(b, c, 'second')
        if operation in ('apply', 'redo'):
            current = history.undo(c)
        else:
            current = c
        return history, current, Project(name='D')

    def test_failed_pack_does_not_discard_undo_or_redo(self):
        for operation in ('apply', 'undo', 'redo'):
            with self.subTest(operation=operation):
                history, current, candidate = self.prepared(operation)
                before = (list(history.undo_items), list(history.redo_items))
                data = current.to_dict()
                with patch.object(history, 'pack', side_effect=OSError('snapshot failed')):
                    with self.assertRaises(OSError):
                        if operation == 'apply':
                            history.apply(current, candidate, 'new')
                        else:
                            getattr(history, operation)(current)
                self.assertEqual((history.undo_items, history.redo_items), before)
                self.assertEqual(current.to_dict(), data)
                # A retry is still usable after the injected error.
                if operation == 'apply':
                    self.assertIs(history.apply(current, candidate, 'new'), candidate)
                else:
                    self.assertEqual(getattr(history, operation)(current).name,
                                     'B' if operation == 'undo' else 'C')

    def test_failed_decode_does_not_consume_history(self):
        for operation in ('undo', 'redo'):
            with self.subTest(operation=operation):
                history, current, _ = self.prepared(operation)
                stack = history.undo_items if operation == 'undo' else history.redo_items
                original = stack[-1]
                stack[-1] = (original[0], b'corrupt compressed snapshot')
                before = (list(history.undo_items), list(history.redo_items))
                with self.assertRaises(zlib.error):
                    getattr(history, operation)(current)
                self.assertEqual((history.undo_items, history.redo_items), before)
                stack[-1] = original
                self.assertEqual(getattr(history, operation)(current).name,
                                 'B' if operation == 'undo' else 'C')

    def test_successful_branch_and_budget_are_unchanged(self):
        a, b, c, d = (Project(name=name) for name in ('A', 'B', 'C', 'D'))
        history = History(limit=1)
        history.apply(a, b, 'first')
        history.apply(b, c, 'second')
        self.assertEqual(len(history.undo_items), 1)
        self.assertEqual(history.undo(c).name, 'B')
        self.assertIs(history.apply(b, d, 'branch'), d)
        self.assertEqual(history.redo_items, [])
        self.assertIs(history.redo(d), d)
        tiny = History(max_bytes=1)
        tiny.apply(a, b, 'too large')
        self.assertEqual(tiny.retained_bytes, 0)
        self.assertIs(tiny.undo(b), b)


class LargeProjectIntegrityTests(unittest.TestCase):
    def test_50000_block_save_undo_recovery_after_interrupted_replace(self):
        # A regular synthetic 100 x 100 x 5 grid, not a resource estimate.
        blocks = []
        for n in range(50_000):
            i, j, k = n % 100, n // 100 % 100, n // 10_000
            blocks.append(dict(i=i, j=j, k=k,
                               x=500005 + 10*i, y=5300005 + 10*j,
                               z=1005 + 10*k, dx=10, dy=10, dz=10,
                               grade=(None, 0.0, 1.25)[n % 3],
                               density=2.7, domain='Хүдэр',
                               attributes={'source_id': f'BLK-{n:05d}'}))
        project = Project(name='50,000 блокийн туршилт', crs='UTM 48N',
                          crs_code='EPSG:32648', grade_unit='g/t',
                          workspace={'block_model': {'blocks': blocks,
                              'bounds': [500000, 5300000, 1000, 501000, 5301000, 1050],
                              'size': [10, 10, 10], 'grid_angles': [90, 0, 0]}})
        expected = project.to_dict()
        edited = deepcopy(project)
        edited.workspace['block_model']['blocks'][0]['grade'] = 2.5
        expected_edited = edited.to_dict()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            saved = root/'original.rmine'
            save_project(saved, project)
            original_bytes = saved.read_bytes()
            self.assertTrue(load_project(saved).to_dict() == expected,
                            'Save/Load changed one or more project fields')
            history = History()
            history.apply(project, edited, 'grade edit')
            undone = history.undo(edited)
            self.assertTrue(undone.to_dict() == expected, 'Undo mismatch')
            redone = history.redo(undone)
            self.assertTrue(redone.to_dict() == expected_edited, 'Redo mismatch')
            self.assertLessEqual(history.retained_bytes, history.max_bytes)
            recovery = RecoveryStore(root/'recovery', 'interrupted')
            first = recovery.write(project, saved)
            first_bytes = first.read_bytes()
            actual_replace = os.replace

            def fail_current_replace(source, target):
                if Path(target) == first:
                    raise OSError('simulated interrupted atomic replace')
                actual_replace(source, target)

            # Rotation may succeed, but failure publishing the new generation
            # must leave the last successfully saved recovery readable.
            with patch('rainymine.core.os.replace', side_effect=fail_current_replace):
                with self.assertRaises(OSError):
                    recovery.write(redone, saved)
            self.assertEqual(first.read_bytes(), first_bytes)
            self.assertTrue(recovery.read(recovery.previous)[0].to_dict() == expected)
            self.assertFalse(list(recovery.root.glob('.rainymine-*')))
            restart = RecoveryStore(root/'recovery', 'restart')
            restored, metadata = restart.adopt(first)
            self.assertTrue(restored.to_dict() == expected, 'Recovery mismatch')
            self.assertEqual(metadata['original_path'], str(saved))
            self.assertEqual(saved.read_bytes(), original_bytes)
            destination = root/'restored.rmine'
            save_project(destination, restored)
            restart.clear()
            self.assertTrue(load_project(destination).to_dict() == expected)
            self.assertFalse(restart.path.exists())
            self.assertFalse(first.exists())
            self.assertEqual(recovery.previous.read_bytes(), first_bytes)


if __name__ == '__main__':
    unittest.main()
