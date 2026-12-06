import errno
import io
import json
from types import SimpleNamespace

import pytest

from framerudiments import Project, render
from framerudiments.demo import create_demo
from framerudiments.progress import ProgressReporter
from framerudiments import storage_wait as space


def test_storage_pause_keeps_counts_and_checks_every_five_minutes(tmp_path, monkeypatch):
    reporter = ProgressReporter(tmp_path, 100, mode='chunked-sequential', stream=io.StringIO())
    reporter.start('rendering chunks', completed_frames=40, finalized_frames=30)
    reporter.active(40)
    free = iter([0, 50, 100])
    monkeypatch.setattr(space, 'shutil', SimpleNamespace(disk_usage=lambda _: SimpleNamespace(free=next(free))))
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        value = json.loads(reporter.path.read_text())
        assert value['state'] == 'paused'
        assert value['phase'] == 'waiting for disk space'
        assert value['completed_frames'] == 40 and value['finalized_frames'] == 30
        assert value['active_frame'] == 40 and value['error'] is None
        assert value['estimated_completion_at'] is None
        assert value['storage_wait']['recheck_seconds'] == 300
    monkeypatch.setattr(space, 'time', SimpleNamespace(sleep=sleep))
    try:
        space.wait_for_space(tmp_path, 100, progress=reporter)
        assert sleeps == [300, 300]
        value = json.loads(reporter.path.read_text())
        assert value['state'] == 'running' and value['phase'] == 'rendering chunks'
        assert value['completed_frames'] == 40 and value['storage_wait'] is None
    finally:
        reporter.close()


def test_storage_pause_can_be_interrupted_without_claiming_completion(tmp_path, monkeypatch):
    reporter = ProgressReporter(tmp_path, 10, mode='chunked-sequential', stream=io.StringIO())
    reporter.start('rendering chunks', completed_frames=3, finalized_frames=3)
    monkeypatch.setattr(space, 'shutil', SimpleNamespace(disk_usage=lambda _: SimpleNamespace(free=0)))
    def interrupt(_):
        raise KeyboardInterrupt
    monkeypatch.setattr(space, 'time', SimpleNamespace(sleep=interrupt))
    try:
        with pytest.raises(KeyboardInterrupt):
            space.wait_for_space(tmp_path, 100, progress=reporter)
        assert json.loads(reporter.path.read_text())['finalized_frames'] == 3
    finally:
        reporter.close()


def test_storage_wait_does_not_inflate_render_speed_estimate(tmp_path, monkeypatch):
    from framerudiments import progress as progress_module
    clock = [0.0]
    monkeypatch.setattr(progress_module, 'time', SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda _: None))
    reporter = ProgressReporter(tmp_path, 100, mode='chunked-sequential', stream=io.StringIO())
    reporter.start('rendering chunks')
    try:
        clock[0] = 20
        reporter.advance(10)
        reporter.pause_for_storage(100, 0, 300)
        clock[0] = 320
        assert reporter._snapshot()['estimated_remaining_seconds'] is None
        reporter.resume_from_storage()
        value = reporter._snapshot()
        assert value['paused_seconds'] == 300
        assert value['average_seconds_per_frame'] == 2
        assert value['estimated_remaining_seconds'] == 180
    finally:
        reporter.close()


def test_full_redirected_log_cannot_abort_storage_wait(tmp_path, monkeypatch):
    class FullLog:
        def write(self, text):
            raise OSError(errno.ENOSPC, 'redirected log is full')
        def flush(self):
            raise OSError(errno.ENOSPC, 'redirected log is full')
    free = iter([0, 100])
    monkeypatch.setattr(space, 'shutil', SimpleNamespace(disk_usage=lambda _: SimpleNamespace(free=next(free))))
    monkeypatch.setattr(space.sys, 'stderr', FullLog())
    sleeps = []
    monkeypatch.setattr(space, 'time', SimpleNamespace(sleep=sleeps.append))
    reporter = ProgressReporter(tmp_path, 10, mode='chunked-sequential', stream=FullLog())
    reporter.start('rendering chunks', completed_frames=3, finalized_frames=3)
    try:
        space.wait_for_space(tmp_path, 100, progress=reporter)
        assert sleeps == [300]
        value = json.loads(reporter.path.read_text())
        assert value['state'] == 'running' and value['completed_frames'] == 3
    finally:
        reporter.close()


def test_full_disk_detection_is_specific_and_bounded(tmp_path):
    import shutil
    assert space.disk_full(OSError(errno.ENOSPC, 'full'))
    assert not space.disk_full(OSError(errno.EACCES, 'denied'))
    assert not space.disk_full(BrokenPipeError())
    assert space.disk_full(shutil.Error([('source', 'target', '[Errno 28] No space left on device')]))
    assert not space.disk_full(shutil.Error([('source', 'target', '[Errno 13] Permission denied')]))
    (tmp_path/'encode.log').write_text('encoder unavailable')
    assert not space.encoder_disk_full(tmp_path)
    (tmp_path/'chunks').mkdir()
    (tmp_path/'chunks/chunk-0002.log').write_text('Error muxing a packet: No space left on device')
    (tmp_path/'failure.json').write_text(json.dumps(dict(active_chunk=dict(index=2))))
    assert space.encoder_disk_full(tmp_path)


def demo(tmp_path, monkeypatch):
    import os
    font = os.environ.get('FRAMERUDIMENTS_TEST_FONT')
    if not font:
        pytest.skip('Set FRAMERUDIMENTS_TEST_FONT')
    return create_demo(tmp_path/'demo', font, width=180, height=320)


def test_capacity_retry_rebuilds_original_project_and_requests_native_resume(tmp_path, monkeypatch):
    project = Project.load(demo(tmp_path, monkeypatch))
    source = project.audio_ref['path']
    out = tmp_path/'render'
    out.mkdir()
    (out/'chunk-plan.json').write_text('{}')
    (out/'render-progress.json').write_text(json.dumps(dict(completed_frames=4, finalized_frames=3)))
    attempts = []
    waits = []

    @space.retry_storage
    def render_attempt(p, output, **options):
        attempts.append(options.copy())
        if len(attempts) == 1:
            p.data['title'] = 'mutated attempted staging'
            raise OSError(errno.ENOSPC, 'synthetic capacity failure')
        assert p.data['title'] != 'mutated attempted staging'
        assert p.audio_ref['path'] == source
        assert options['resume'] is True
        return 'native resumed'
    monkeypatch.setattr(space, 'wait_for_space', lambda *a, **k: waits.append((a, k)))
    assert render_attempt(project, out, chunked=True, crf=14) == 'native resumed'
    assert len(waits) == 1 and attempts[1]['crf'] == 14


def test_non_capacity_error_is_never_silently_retried(tmp_path, monkeypatch):
    project = Project.load(demo(tmp_path, monkeypatch))
    out = tmp_path/'render'
    out.mkdir()
    (out/'chunk-plan.json').write_text('{}')
    # A previous attempt's storage log must not hide a fresh source failure.
    (out/'encode.log').write_text('No space left on device')
    @space.retry_storage
    def attempt(*a, **k):
        raise ValueError('source hash changed')
    with pytest.raises(ValueError, match='source hash changed'):
        attempt(project, out, chunked=True)


def test_cache_admission_waits_instead_of_failing(tmp_path, monkeypatch):
    from framerudiments.work_cache import WorkingCache
    cache = WorkingCache(tmp_path/'cache', tmp_path/'delivery/render', reserve_bytes=8192,
                         min_free_bytes=0)
    probes = []
    def admission(path, required, **kwargs):
        probes.append(required)
        kwargs['on_wait'](required, 0)
        assert json.loads(cache.status_path.read_text())['state'] == 'paused'
        assert json.loads(cache.status_path.read_text())['storage_wait']['recheck_seconds'] == 300
    monkeypatch.setattr('framerudiments.work_cache.wait_for_space', admission)
    try:
        cache.prepare()
        assert len(probes) == 4
        assert all(x.exists() for x in cache.reservations.values())
    finally:
        cache.release_reservations()
        cache.lease.close()


def test_cache_retry_wait_replaces_failed_progress_with_paused_state(tmp_path, monkeypatch):
    from framerudiments.work_cache import WorkingCache
    cache = WorkingCache(tmp_path/'cache', tmp_path/'delivery/render', reserve_bytes=8192,
                         min_free_bytes=0)
    cache.prepare()
    cache.output.mkdir()
    (cache.output/'plan.json').write_text('{}')
    (cache.output/'render-progress.json').write_text(json.dumps(dict(
        state='failed', error='No space left on device', completed_frames=40, finalized_frames=30)))
    cache.fail(OSError(errno.ENOSPC, 'synthetic interruption'))
    cache = WorkingCache(tmp_path/'cache', tmp_path/'delivery/render', reserve_bytes=8192,
                         min_free_bytes=0)
    def admission(path, required, **kwargs):
        kwargs['on_wait'](required, 0)
        progress = json.loads((cache.output/'render-progress.json').read_text())
        assert progress['state'] == 'paused' and progress['error'] is None
        assert progress['completed_frames'] == 40 and progress['finalized_frames'] == 30
        assert progress['storage_wait']['recheck_seconds'] == 300
    monkeypatch.setattr('framerudiments.work_cache.wait_for_space', admission)
    try:
        cache.prepare(resume=True)
    finally:
        cache.release_reservations()
        cache.lease.close()


def test_verified_delivery_retries_only_incomplete_file_after_full_disk(tmp_path, monkeypatch):
    import importlib
    from framerudiments.io import sha256, write_json
    from framerudiments.work_cache import WorkingCache
    module = importlib.import_module('framerudiments.work_cache')
    cache = WorkingCache(tmp_path/'cache', tmp_path/'delivery/render', reserve_bytes=128*1024,
                         min_free_bytes=0)
    cache.prepare()
    cache.begin_render()
    cache.output.mkdir()
    (cache.output/'qa').mkdir()
    movie = cache.output/'video.mp4'
    movie.write_bytes(b'synthetic verified video')
    result = dict(state='technical-QA passed', frames=1,
                  output=dict(path=str(movie), sha256=sha256(movie), bytes=movie.stat().st_size))
    write_json(cache.output/'manifest.json', result)
    write_json(cache.output/'candidate-health.json', dict(artifacts=[result['output']]))
    progress = cache.output/'render-progress.json'
    write_json(progress, dict(state='completed', completed_frames=1, finalized_frames=1))
    progress_hash = sha256(progress)
    original = module.shutil.copystat
    failed = []
    sleeps = []
    def capacity_once(source, target, **kwargs):
        if str(source).endswith('video.mp4') and not failed:
            failed.append(True)
            raise OSError(errno.ENOSPC, 'controlled destination capacity failure')
        return original(source, target, **kwargs)
    def sleep(seconds):
        sleeps.append(seconds)
        assert cache._status['state'] == 'paused'
        assert cache._status['storage_wait']['recheck_seconds'] == 300
        assert sha256(progress) == progress_hash
    monkeypatch.setattr(module.shutil, 'copystat', capacity_once)
    monkeypatch.setattr(module.time, 'sleep', sleep)
    try:
        promoted = cache.promote(result)
        assert sleeps == [300]
        assert sha256(progress) == progress_hash
        assert sha256(cache.final_output/'render-progress.json') == progress_hash
        assert promoted['output']['sha256'] == sha256(cache.final_output/'video.mp4')
        assert (cache.final_output/'video.mp4').read_bytes() == b'synthetic verified video'
    finally:
        cache.release_reservations()
        cache.lease.close()


def test_real_chunked_encode_pauses_between_frames_then_passes_qa(tmp_path, monkeypatch):
    import os
    if not os.environ.get('FRAMERUDIMENTS_FFMPEG'):
        pytest.skip('Set FRAMERUDIMENTS_FFMPEG')
    path = demo(tmp_path, monkeypatch)
    from framerudiments.compositor import Compositor
    calls = []
    original = Compositor.frame
    slept = []
    def frame(self, n, **kwargs):
        calls.append(n)
        return original(self, n, **kwargs)
    monkeypatch.setattr(Compositor, 'frame', frame)
    def capacity(_):
        return SimpleNamespace(free=0 if len(calls) == 7 and not slept else 1024**4)
    monkeypatch.setattr(space, 'shutil', SimpleNamespace(disk_usage=capacity))
    def sleep(seconds):
        assert len(calls) == 7
        slept.append(seconds)
    monkeypatch.setattr(space, 'time', SimpleNamespace(sleep=sleep))
    out = tmp_path/'render'
    result = render(path, out, chunked=True, preset='ultrafast', min_free_bytes=1)
    assert slept == [300]
    assert result['verification']['full_decode'] == 'passed'
    assert calls == list(range(result['frames']))
    status = json.loads((out/'render-progress.json').read_text())
    assert status['state'] == 'completed' and status['error'] is None
