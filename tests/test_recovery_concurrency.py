"""Cross-process D03 recovery races; no production data."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from rainymine.core import Project
from rainymine.recovery import RecoveryStore


ROOT = Path(__file__).resolve().parents[1]
ADOPT_WORKER = """
from pathlib import Path
import sys
import time
from rainymine import recovery
root = Path(sys.argv[1])
current = recovery.RecoveryStore(root, 'adopter')
actual_write = recovery.atomic_write
def pause_before_publish(path, text):
    if Path(path) == current.path:
        (root / 'ready').touch()
        deadline = time.monotonic() + 30
        while not (root / 'release').exists():
            if time.monotonic() > deadline:
                raise RuntimeError('parent did not release adoption')
            time.sleep(.02)
    return actual_write(path, text)
recovery.atomic_write = pause_before_publish
current.adopt(root / 'source.recovery')
"""
LOCK_WORKER = """
from pathlib import Path
import sys
import time
from rainymine.recovery import RecoveryStore
root = Path(sys.argv[1])
with RecoveryStore(root, 'worker')._mutation_lock():
    (root / 'ready').touch()
    time.sleep(60)
"""

LIVE_WORKER = """
from pathlib import Path
import sys
import time
from rainymine.core import Project
from rainymine.recovery import RecoveryStore
root = Path(sys.argv[1])
store = RecoveryStore(root, 'live', live=True)
store.write(Project(name='Active previous'))
store.write(Project(name='Active latest'))
(root / 'ready').touch()
time.sleep(60)
"""


class RecoveryConcurrencyTests(unittest.TestCase):
    def start_worker(self, root, code):
        process = subprocess.Popen([sys.executable, '-c', code, str(root)],
                                   cwd=ROOT, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE)
        def cleanup():
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=15)
        self.addCleanup(cleanup)
        deadline = time.monotonic() + 15
        try:
            while not (root / 'ready').exists():
                if process.poll() is not None:
                    _, stderr = process.communicate(timeout=5)
                    self.fail(f'worker exited early: {stderr.decode(errors="replace")}')
                if time.monotonic() > deadline:
                    self.fail('worker did not reach the synchronization point')
                time.sleep(.02)
        except BaseException:
            cleanup()
            raise
        return process

    def test_adopt_cannot_unlink_a_concurrent_new_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = RecoveryStore(root, 'source')
            selected = source.write(Project(name='Selected'))
            before = selected.read_bytes()
            worker = self.start_worker(root, ADOPT_WORKER)
            try:
                # The other process has read Selected but not published its copy.
                # Without serialization this would overwrite Selected, then adopt
                # would unlink Newest instead of the snapshot it actually read.
                with self.assertRaises(OSError):
                    source.write(Project(name='Newest'))
                self.assertEqual(selected.read_bytes(), before)
                self.assertFalse(source.previous.exists())
            finally:
                (root / 'release').touch()
                _, stderr = worker.communicate(timeout=15)
            self.assertEqual(worker.returncode, 0, stderr.decode(errors='replace'))
            adopter = RecoveryStore(root, 'adopter')
            self.assertEqual(adopter.read(adopter.path)[0].name, 'Selected')
            self.assertFalse(selected.exists())
            # A normal retry after the adoption completes succeeds.
            source.write(Project(name='Newest'))
            self.assertEqual(source.read(selected)[0].name, 'Newest')

    def test_process_death_releases_lock_without_deleting_existing_snapshots(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = RecoveryStore(root, 'source')
            selected = source.write(Project(name='Before'))
            before = selected.read_bytes()
            adopter = RecoveryStore(root, 'adopter')
            worker = self.start_worker(root, LOCK_WORKER)
            try:
                for action in (lambda: source.write(Project(name='After')),
                               lambda: adopter.adopt(selected), source.clear):
                    with self.assertRaises(OSError):
                        action()
                self.assertEqual(selected.read_bytes(), before)
                self.assertFalse(adopter.path.exists())
                self.assertEqual(len(adopter.candidates()), 1)
            finally:
                worker.kill()
                worker.communicate(timeout=15)
            # Windows may release a terminated process's lock asynchronously.
            deadline = time.monotonic() + 10
            while True:
                try:
                    source.write(Project(name='After'))
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(.02)
            self.assertEqual(source.read(source.path)[0].name, 'After')
            source.clear()
            self.assertFalse(source.path.exists())

    def test_idle_live_session_and_stale_candidate_are_not_adoptable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # A dialog may list an orphan just before its owner starts again.
            orphan = RecoveryStore(root, 'live')
            orphan.write(Project(name='Old'))
            adopter = RecoveryStore(root, 'adopter', live=True)
            self.addCleanup(adopter.release)
            stale_path = adopter.candidates()[0]['path']
            worker = self.start_worker(root, LIVE_WORKER)
            try:
                paths = (orphan.path, orphan.previous)
                before = {path: path.read_bytes() for path in paths}
                self.assertEqual(adopter.candidates(), [])
                for path in (stale_path, orphan.previous):
                    with self.assertRaisesRegex(OSError, 'session is still active'):
                        adopter.adopt(path)
                self.assertEqual({path: path.read_bytes() for path in paths}, before)
                self.assertFalse(adopter.path.exists())
            finally:
                worker.kill()
                worker.communicate(timeout=15)
            # A crash releases the lifetime lease even though the lock file
            # remains. Both generations must become recoverable.
            deadline = time.monotonic() + 10
            while not adopter.candidates():
                if time.monotonic() >= deadline:
                    self.fail('live lease did not release after process termination')
                time.sleep(.02)
            self.assertEqual({entry['path'] for entry in adopter.candidates()}, set(paths))
            restored, _ = adopter.adopt(stale_path)
            self.assertEqual(restored.name, 'Active latest')
            self.assertEqual(adopter.read(adopter.path)[0].name, 'Active latest')
            self.assertTrue(orphan.previous.exists())
            self.assertFalse(stale_path.exists())
            self.assertNotIn(adopter.path, [e['path'] for e in orphan.candidates()])
            adopter.release()
            self.assertIn(adopter.path, [e['path'] for e in orphan.candidates()])

    def test_release_is_idempotent_and_clear_does_not_end_a_live_session(self):
        with tempfile.TemporaryDirectory() as directory:
            owner = RecoveryStore(directory, 'live', live=True)
            try:
                owner.write(Project(name='First'))
                owner.clear()
                owner.write(Project(name='Second'))
                observer = RecoveryStore(directory, 'observer')
                self.assertEqual(observer.candidates(), [])
                owner.release()
                owner.release()
                self.assertEqual(observer.candidates()[0]['name'], 'Second')
                owner.write(Project(name='Third'))
                self.assertEqual(observer.candidates(), [])
            finally:
                owner.release()

    def test_lease_failure_does_not_publish_unprotected_autosave(self):
        with tempfile.TemporaryDirectory() as directory:
            owner = RecoveryStore(directory, 'live', live=True)
            owner.write(Project(name='Original'))
            try:
                before = owner.path.read_bytes()
                source = RecoveryStore(directory, 'orphan').write(Project(name='Orphan'))
                for live in (False, True):
                    duplicate = RecoveryStore(directory, 'live', live=live)
                    for action in (lambda: duplicate.write(Project(name='Conflicting')),
                                   duplicate.clear, lambda: duplicate.adopt(source)):
                        with self.assertRaises(OSError):
                            action()
                    self.assertEqual(owner.path.read_bytes(), before)
                    self.assertFalse(owner.previous.exists())
                    self.assertTrue(source.exists())
            finally:
                owner.release()

    def test_write_error_releases_lock_for_next_operation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = RecoveryStore(root, 'source')
            selected = source.write(Project(name='Before'))
            before = selected.read_bytes()
            with patch('rainymine.recovery.atomic_write', side_effect=OSError('disk full')):
                with self.assertRaises(OSError):
                    source.write(Project(name='After'))
            self.assertEqual(selected.read_bytes(), before)
            restored, _ = RecoveryStore(root, 'adopter').adopt(selected)
            self.assertEqual(restored.name, 'Before')


class RecoveryUICommandTests(unittest.TestCase):
    def test_orderly_close_releases_lease_but_cancelled_close_does_not(self):
        from rainymine.ui import Window
        with tempfile.TemporaryDirectory() as directory:
            store = RecoveryStore(directory, 'live', live=True)
            try:
                store.write(Project(name='Unsaved'))
                observer = RecoveryStore(directory, 'observer')
                window = SimpleNamespace(recovery=store, may_discard=Mock(return_value=False),
                                         autosave=Mock(), vtk=Mock())
                event = Mock()
                Window.closeEvent(window, event)
                event.ignore.assert_called_once()
                window.autosave.stop.assert_not_called()
                self.assertFalse(observer.candidates())
                window.may_discard.return_value = True
                # Force a failed cleanup: close must release the lease and
                # preserve the snapshot so another window can recover it.
                with patch.object(store, 'clear', side_effect=OSError('busy')):
                    Window.closeEvent(window, event)
                event.accept.assert_called_once()
                window.autosave.stop.assert_called_once()
                self.assertEqual(observer.candidates()[0]['name'], 'Unsaved')
            finally:
                store.release()

    def test_new_and_demo_keep_current_project_when_recovery_is_busy(self):
        from rainymine.ui import Window
        for command in (Window.new, Window.open_demo):
            with self.subTest(command=command.__name__), tempfile.TemporaryDirectory() as directory:
                store = RecoveryStore(directory, 'current')
                project = Project(name='Unsaved')
                backup = store.write(project)
                before = backup.read_bytes()
                window = SimpleNamespace(recovery=store, project=project,
                                         path=None, dirty=True,
                                         may_discard=lambda: True, refresh=Mock())
                window.guard = lambda callback: Window.guard(window, callback)
                with RecoveryStore(directory, 'other')._mutation_lock(), patch('rainymine.ui.QMessageBox.critical') as error:
                    command(window)
                error.assert_called_once()
                self.assertIs(window.project, project)
                self.assertTrue(window.dirty)
                self.assertIsNone(window.path)
                self.assertEqual(backup.read_bytes(), before)
                window.refresh.assert_not_called()
                # The same command can be retried after the lock is released.
                command(window)
                self.assertIsNot(window.project, project)
                self.assertFalse(window.dirty)
                self.assertFalse(backup.exists())


if __name__ == '__main__':
    unittest.main()
