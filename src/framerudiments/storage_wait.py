"""Pause a source-clocked render for disk capacity without advancing frames."""
from datetime import datetime, timedelta, timezone
import errno
from functools import wraps
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time


RECHECK_SECONDS = 300
_COPY_TREE_ERROR = shutil.Error


def disk_full(error):
    """Only explicit capacity errors qualify for automatic storage recovery."""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if getattr(error, 'errno', None) == errno.ENOSPC or getattr(error, 'winerror', None) == 112:
            return True
        if isinstance(error, _COPY_TREE_ERROR) and error.args and isinstance(error.args[0], list):
            for row in error.args[0]:
                if isinstance(row, (list, tuple)) and len(row) == 3 and str(row[2]).startswith(
                    ('[Errno 28]', '[WinError 112]', '[WinError 39]')
                ):
                    return True
        error = error.__cause__ or error.__context__
    return False


def storage_message(*args, **kwargs):
    """A full redirected log must not abort the capacity wait itself."""
    try:
        print(*args, **kwargs)
    except OSError as error:
        if not disk_full(error):
            raise


def encoder_disk_full(output):
    """Read bounded exact encoder logs; a broken pipe alone is not disk full."""
    output = Path(output)
    logs = [output/'encode.log', output/'assemble.log']
    failure = output/'failure.json'
    try:
        index = json.loads(failure.read_text(encoding='utf-8'))['active_chunk']['index']
        if type(index) is int and 0 <= index < 100000:
            logs.append(output/'chunks'/f'chunk-{index:04d}.log')
    except (OSError, ValueError, KeyError, TypeError):
        pass
    for path in logs:
        try:
            with path.open('rb') as stream:
                stream.seek(0, 2)
                stream.seek(max(0, stream.tell()-8192))
                text = stream.read().lower()
            if b'no space left on device' in text or b'there is not enough space on the disk' in text:
                return True
        except OSError:
            pass
    return False


def _waiting_snapshot(output, required, free):
    """A closed failed attempt has no heartbeat; retain a paused retry snapshot."""
    path = Path(output)/'render-progress.json'
    if not path.is_file():
        return
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        value.update(state='paused', phase='waiting for disk space', error=None,
                     updated_at=datetime.now(timezone.utc).isoformat(),
                     estimated_remaining_seconds=None, estimated_completion_at=None,
                     storage_wait=dict(required_bytes=required, free_bytes=free,
                                       recheck_seconds=RECHECK_SECONDS,
                                       next_check_at=(datetime.now(timezone.utc)+timedelta(
                                           seconds=RECHECK_SECONDS)).isoformat()))
        temporary = path.with_suffix('.space-wait.tmp')
        temporary.write_text(json.dumps(value, indent=2)+'\n', encoding='utf-8')
        temporary.replace(path)
    except OSError as error:
        if not disk_full(error):
            raise


def wait_for_space(path, required_bytes, *, progress=None, retry_snapshot=None, on_wait=None):
    """Check once, then wait five minutes between capacity probes while paused.

    Caller stops feeding FFmpeg and stops painting source frames. FFmpeg may
    drain its bounded in-flight frames; the configured free-space floor must
    include that headroom and ordinary progress/checkpoint writes.
    """
    paused = False
    while True:
        free = shutil.disk_usage(path).free
        if free >= required_bytes:
            if paused and progress is not None:
                progress.resume_from_storage()
            return
        paused = True
        if on_wait is not None:
            on_wait(required_bytes, free)
        if progress is not None:
            progress.pause_for_storage(required_bytes, free, RECHECK_SECONDS)
        elif retry_snapshot is not None:
            _waiting_snapshot(retry_snapshot, required_bytes, free)
        storage_message(f'FrameRudiments paused: disk has {free} bytes free; '
              f'need {required_bytes}; checking again in {RECHECK_SECONDS} seconds',
              file=sys.stderr, flush=True)
        time.sleep(RECHECK_SECONDS)


def retry_storage(render):
    """Retry only an interrupted chunked capacity failure, using native resume."""
    @wraps(render)
    def run(project, output, **kwargs):
        from copy import deepcopy
        from .chunking import should_chunk
        from .project import Project
        from .work_cache import WorkingCache
        # Let the original runner load path inputs inside its error-evidence
        # boundary. Eager validation here would bypass its closed candidate gate.
        original = project if isinstance(project, Project) else None
        # Work-cache staging mutates live input references. Rebuild each attempt
        # from the original authored data, retaining the original source identity.
        data = deepcopy(getattr(original, 'data', None))
        base, project_path = getattr(original, 'base', None), getattr(original, 'path', None)
        attempts = 0
        while True:
            current = project if attempts == 0 else Project(deepcopy(data), base, project_path=project_path)
            try:
                return render(current, output, **kwargs)
            except Exception as error:
                encoder_error = (
                    isinstance(error, (BrokenPipeError, subprocess.CalledProcessError))
                    or isinstance(error, OSError) and error.errno in (errno.EINVAL, errno.EPIPE)
                    or isinstance(error, RuntimeError) and 'FFmpeg failed' in str(error)
                )
                if not disk_full(error) and not encoder_error:
                    raise
                active = Path(output)
                if kwargs.get('work_cache') is not None:
                    active = WorkingCache(kwargs['work_cache'], output,
                                          reserve_bytes=kwargs['reserve_bytes'],
                                          min_free_bytes=kwargs.get('min_free_bytes', 536870912)).output
                if not (active/'chunk-plan.json').is_file():
                    raise
                if not disk_full(error) and not (encoder_error and encoder_disk_full(active)):
                    raise
                if original is None:
                    original = Project.load(project)
                    data, base, project_path = deepcopy(original.data), original.base, original.path
                if data is None:
                    raise
                use_chunks = should_chunk(original) if kwargs.get('chunked') is None else kwargs['chunked']
                if not use_chunks:
                    raise
                # The old encoder has already been closed by the native handler.
                # Native resume quarantines its incomplete chunk and validates the
                # immutable prefix. No partial MP4 is appended or treated as done.
                wait_for_space(active, max(1, kwargs.get('min_free_bytes', 536870912)),
                               retry_snapshot=active)
                kwargs['resume'] = True
                attempts += 1
    return run
