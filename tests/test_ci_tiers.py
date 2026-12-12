"""Protect the trigger split and exact-release publication boundaries."""
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]


def workflow(name):
    return (ROOT / '.github/workflows' / name).read_text(encoding='utf-8')


def block(text, key, *, indent=0):
    """Read one checked-in YAML mapping block without a new runtime dependency."""
    heading = ' ' * indent + key + ':'
    match = re.search(rf'^{re.escape(heading)}\n((?:^ {{{indent + 1}}}[^\n]*\n|^\n)*)', text + '\n', re.MULTILINE)
    assert match, key
    return match.group(1)


def test_routine_ci_keeps_smoke_but_reserves_the_native_matrix():
    text = workflow('ci.yml')
    assert {'workflow_call', 'push', 'pull_request', 'workflow_dispatch'} == set(
        re.findall(r'^  (\w+):$', block(text, 'on'), re.MULTILINE))
    jobs = block(text, 'jobs')
    smoke = block(jobs, 'smoke', indent=2)
    assert "!inputs.full && github.event_name != 'workflow_dispatch'" in smoke
    assert 'ruff check .' in smoke and 'tests/test_video_adapters_m11.py' in smoke
    assert 'tests/test_effect_graph_project_integration.py' in smoke
    assert "not r.findall('.//skipped')" in smoke
    for job in ('render-tests', 'midi-controls-qualification', 'effect-graph-parity',
                'preview-stream-qualification', 'visualiser-acceptance'):
        assert "if: inputs.full || github.event_name == 'workflow_dispatch'" in block(jobs, job, indent=2)


def test_release_waits_for_full_ci_and_specialist_jobs_at_the_tagged_source():
    jobs = block(workflow('release.yml'), 'jobs')
    source = block(jobs, 'source', indent=2)
    assert "assert sha == tagged_sha" in source
    assert "os.environ['GITHUB_REF'] == f'refs/tags/{tag}'" in source
    assert "'--is-ancestor','HEAD','origin/main'" in source
    assert 'full: true' in block(jobs, 'validate', indent=2)
    build = block(jobs, 'build', indent=2)
    specialist = {'authoring', 'colour-aov', 'gstreamer', 'openfx', 'timeline-otio', 'usd', 'vision', 'vision-live'}
    gpu = {'webgpu', 'vulkan'}
    assert set(re.search(r'needs: \[([^\n]+)\]', build)[1].split(', ')) == specialist | gpu | {'source', 'validate'}
    for name in gpu:
        child = block(jobs, name, indent=2)
        assert 'needs: source' in child and f'uses: ./.github/workflows/{name}-m15.yml' in child
        assert 'workflow_call:' in block(workflow(f'{name}-m15.yml'), 'on')
    for name in specialist:
        child = block(jobs, name, indent=2)
        assert 'needs: source' in child
        path = re.search(r'uses: \./\.github/workflows/([^\n ]+)', child)[1]
        triggers = block(workflow(path), 'on')
        assert 'workflow_call:' in triggers
        assert 'paths: &' in block(triggers, 'push', indent=2)
        assert 'paths: *' in block(triggers, 'pull_request', indent=2)
    assert 'ref: ${{ needs.source.outputs.sha }}' in build
    assert 'python -m build' in build and 'Clean wheel install and encoded smoke test' in build
    assert 'SOURCE_COMMIT.txt SOURCE_TAG.txt > SHA256SUMS.txt' in build
    publish = block(jobs, 'github-release', indent=2)
    assert publish.index('gh release create') < publish.index('name: release-gallery-source')


def test_gallery_only_starts_after_a_successful_same_repo_release():
    text = workflow('visualisation-gallery.yml')
    trigger = block(text, 'on')
    assert trigger.strip() == 'workflow_run:\n    workflows: [Release FrameRudiments]\n    types: [completed]'
    jobs = block(text, 'jobs')
    source = block(jobs, 'release-source', indent=2)
    assert "github.event.workflow_run.conclusion == 'success'" in source
    assert 'github.event.workflow_run.head_repository.full_name == github.repository' in source
    assert 'run-id: ${{ github.event.workflow_run.id }}' in source
    assert 'name: release-gallery-source' in source
    assert 'test "$sha" = "$RELEASE_SHA"' in source
    assert 'cmp SOURCE_COMMIT.txt published/SOURCE_COMMIT.txt' in source
    build = block(jobs, 'build-gallery', indent=2)
    assert 'ref: refs/tags/${{ needs.release-source.outputs.tag }}' in build
    assert 'test "$(git rev-parse HEAD)" = "$RELEASE_SHA"' in build
    assert 'persist-credentials: false' in build
    assert 'pages: write' not in build and 'id-token: write' not in build
    deploy = block(jobs, 'deploy-pages', indent=2)
    assert 'needs: [release-source, build-gallery]' in deploy
    assert 'name: github-pages' in deploy
    assert 'gh release view' in deploy and "if: steps.latest.outputs.deploy == 'true'" in deploy