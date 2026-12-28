"""Atomic per-session recovery, including projects that have never been saved."""
from contextlib import contextmanager
import json
import os
import time
import uuid
from pathlib import Path
from .core import Project, MAX_FILE, atomic_write, finite


class RecoveryStore:
    def __init__(self, root, session=None, *, live=False):
        self.root = Path(root)
        self.session = session or uuid.uuid4().hex
        if not self.session.isalnum():
            raise ValueError('Invalid recovery session')
        self.path = self.root / (self.session + '.recovery')
        self.previous = self.root / (self.session + '.previous.recovery')
        self._live = live
        self._lease = None

    @contextmanager
    def _file_lock(self, path, busy_message):
        """Nonblocking OS lock on a stable path, released on process death."""
        self.root.mkdir(parents=True, exist_ok=True)
        # Never unlink a lock file: on POSIX that can split the lock across
        # two different inodes while another process still holds a handle.
        with path.open('a+b') as handle:
            handle.seek(0)
            try:
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise OSError(busy_message) from exc
            try:
                yield
            finally:
                try:
                    if os.name == 'nt':
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass

    def _mutation_lock(self):
        """Serialize all recovery mutations sharing one local directory."""
        return self._file_lock(self.root / '.mutation.lock',
                               'Recovery directory cannot be locked; retry when free')

    def _session_lock(self, session):
        return self._file_lock(self.root / (session + '.lease'),
                               'Recovery session is still active or cannot be locked')

    def _snapshot_session(self, path):
        canonical = Path(path).resolve()
        if canonical.parent != self.root.resolve():
            raise ValueError('Recovery must be inside the recovery directory')
        name = canonical.name
        suffix = '.previous.recovery' if name.endswith('.previous.recovery') else '.recovery'
        if not name.endswith(suffix) or not name[:-len(suffix)].isalnum():
            raise ValueError('Invalid recovery snapshot name')
        return name[:-len(suffix)]

    def _ensure_live_lease(self):
        """Before publishing an autosave, hold a lease until window close.

        Lazy acquisition allows opening the app even when the recovery folder
        is unavailable. A backup must not be published without its lease.
        """
        if self._live and self._lease is None:
            lease = self._session_lock(self.session)
            lease.__enter__()
            self._lease = lease

    @contextmanager
    def _own_session_lock(self):
        # Headless callers do not hold a lifetime lease, but their mutations
        # must still respect a live window with the same session identifier.
        if self._live:
            self._ensure_live_lease()
            yield
        else:
            with self._session_lock(self.session):
                yield

    def release(self):
        """Release the lifetime lease on orderly close; never delete snapshots."""
        if self._lease is not None:
            lease, self._lease = self._lease, None
            lease.__exit__(None, None, None)

    def write(self, project, original_path=None):
        with self._own_session_lock(), self._mutation_lock():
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
        session = self._snapshot_session(source)
        # The lifetime lease rejects even an idle window's snapshots. Hold
        # the directory mutation lock and the source lease until publication
        # and cleanup complete; a stale candidate cannot bypass this check.
        with self._own_session_lock(), self._mutation_lock(), self._session_lock(session):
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
                session = self._snapshot_session(path)
                # Do not offer either generation of an active window. Probe
                # again in adopt(), because this list may become stale.
                with self._session_lock(session):
                    project, document = self.read(path)
                result.append({'path': path, 'name': project.name,
                               'saved_at': document['saved_at'],
                               'original_path': document.get('original_path')})
            except (OSError, ValueError, KeyError, TypeError, RecursionError):
                # Preserve damaged snapshots for manual recovery; never delete them.
                continue
        return sorted(result, key=lambda item: item['saved_at'], reverse=True)

    def clear(self):
        with self._own_session_lock(), self._mutation_lock():
            self.previous.unlink(missing_ok=True)
            self.path.unlink(missing_ok=True)
