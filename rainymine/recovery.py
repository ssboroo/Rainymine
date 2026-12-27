"""Atomic per-session recovery, including projects that have never been saved."""
from contextlib import contextmanager
import json
import os
import time
import uuid
from pathlib import Path
from .core import Project, MAX_FILE, atomic_write, finite


class RecoveryStore:
    def __init__(self, root, session=None):
        self.root = Path(root)
        self.session = session or uuid.uuid4().hex
        if not self.session.isalnum():
            raise ValueError('Invalid recovery session')
        self.path = self.root / (self.session + '.recovery')
        self.previous = self.root / (self.session + '.previous.recovery')

    @contextmanager
    def _mutation_lock(self):
        """Serialize writers/restore/clear sharing one local recovery directory.

        Keep the lock file itself: deleting a lock path can split the lock
        across different file objects on POSIX. The OS releases the lock on
        handle close, including process exit; contention never waits in the UI.
        """
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / '.mutation.lock').open('a+b') as handle:
            handle.seek(0)
            try:
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise OSError('Recovery directory cannot be locked; retry when free') from exc
            try:
                yield
            finally:
                # Explicit unlock avoids a possible delayed release on Windows.
                # Close is still the fallback if unlock fails or the process dies.
                try:
                    if os.name == 'nt':
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass

    def write(self, project, original_path=None):
        with self._mutation_lock():
            return self._write_locked(project, original_path)

    def _write_locked(self, project, original_path=None):
        document = {'schema': 1, 'saved_at': time.time(),
                    'original_path': str(original_path) if original_path else None,
                    'project': project.to_dict()}
        text = json.dumps(document, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        if len(text.encode('utf-8')) > MAX_FILE:
            raise ValueError('Recovery exceeds project size limit')
        # Rotate only readable generations. If either write fails, keep the last
        # usable snapshot. Never touch the project file at original_path.
        if self.path.is_file():
            try:
                self.read(self.path)
            except (ValueError, KeyError, TypeError, RecursionError):
                pass
            else:
                atomic_write(self.previous, self.path.read_text(encoding="utf-8"))
        atomic_write(self.path, text)
        return self.path

    def read(self, path):
        path = Path(path)
        if path.resolve().parent != self.root.resolve() or path.suffix != '.recovery':
            raise ValueError('Recovery must be inside the recovery directory')
        if path.stat().st_size > MAX_FILE:
            raise ValueError('Recovery exceeds project size limit')
        document = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(document,dict) or document.get('schema') != 1:
            raise ValueError('Unsupported recovery schema')
        finite(document.get('saved_at'))
        if document['saved_at']<=0 or (document.get('original_path') is not None and not isinstance(document['original_path'],str)):
            raise ValueError('Invalid recovery metadata')
        return Project.from_dict(document['project']), document

    def adopt(self, path):
        """Move a validated snapshot into this session without losing the source."""
        source = Path(path)
        # An alternate spelling of a current-session path (relative path,
        # "..", or an alias) must not be adopted and then unlinked.
        if source.resolve() in (self.path.resolve(), self.previous.resolve()):
            raise ValueError('Recovery already belongs to this session')
        # Hold the same lock from source validation through publication and
        # cleanup. Otherwise another session can replace source after read()
        # and the unlink below can remove a newer, unadopted snapshot.
        with self._mutation_lock():
            project, document = self.read(source)
            self._write_locked(project, document.get('original_path'))
            try:
                source.unlink()
            except OSError:
                # The new current-session copy is already durable. A duplicate
                # is safer than failing or deleting the only good copy.
                pass
            return project, document

    def candidates(self):
        result = []
        for path in self.root.glob('*.recovery'):
            if path in (self.path, self.previous):
                continue
            try:
                project, document = self.read(path)
                result.append({'path': path, 'name': project.name,
                               'saved_at': document['saved_at'],
                               'original_path': document.get('original_path')})
            except (OSError, ValueError, KeyError, TypeError, RecursionError):
                # Preserve damaged snapshots for manual recovery; never delete them.
                continue
        return sorted(result, key=lambda item: item['saved_at'], reverse=True)

    def clear(self):
        with self._mutation_lock():
            self.previous.unlink(missing_ok=True)
            self.path.unlink(missing_ok=True)
