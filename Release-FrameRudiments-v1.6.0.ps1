# Run from the FrameRudiments repository using Windows PowerShell 5.1 or newer.
# Save this script outside the working tree. Requires git, authenticated gh,
# and Python 3.11+ on PATH. No force pushes or tag rewrites.
[CmdletBinding()]
param(
    [switch]$PrepareOnly,
    [switch]$Resume,
    [ValidateRange(1,180)][int]$TimeoutMinutes = 45
)
$ErrorActionPreference = 'Stop'
$repo = 'kieransimkin/FrameRudiments'
$base = '7069e1b5e8ad806034784d801b6ebd757b74354b'
$version = '1.6.0'
$tag = "v$version"
function Run([string]$exe, [string[]]$argv) {
    & $exe @argv
    if ($LASTEXITCODE -ne 0) { throw "$exe failed (exit $LASTEXITCODE): $($argv -join ' ')" }
}
function Invoke-GitChecked([string[]]$argv) { Run 'git' $argv }
function Read-Runs([string[]]$argv) {
    $json = (Run 'gh' $argv) -join "`n"
    return @($json | ConvertFrom-Json)
}
function Assert-Clean {
    if (@(Invoke-GitChecked @('status','--porcelain')).Count -gt 0) {
        throw 'Working tree is dirty. Keep this script outside the checkout and commit/stash local changes first.'
    }
}
function Get-Head { return (Invoke-GitChecked @('rev-parse','HEAD')).Trim() }
function Assert-RemoteHead([string]$sha) {
    $remote = @(Invoke-GitChecked @('ls-remote','origin','refs/heads/main'))
    if ($remote.Count -ne 1 -or ($remote[0] -split '\s+')[0] -ne $sha) {
        throw 'origin/main has moved or could not be verified. Do not tag a different commit.'
    }
}
function Wait-MainCI([string]$sha) {
    $deadline = (Get-Date).AddMinutes($TimeoutMinutes)
    $stable = 0
    $prior = ''
    while ((Get-Date) -lt $deadline) {
        $runs = @(Read-Runs @('run','list','--repo',$repo,'--branch','main','--commit',$sha,'--event','push','--limit','100','--json','databaseId,workflowName,headSha,status,conclusion,url,createdAt'))
        $runs = @($runs | Where-Object { $_.headSha -eq $sha } | Sort-Object createdAt -Descending | Group-Object workflowName | ForEach-Object { $_.Group[0] })
        $core = @($runs | Where-Object { $_.workflowName -eq 'FrameRudiments CI' })
        $failed = @($runs | Where-Object { $_.status -eq 'completed' -and $_.conclusion -ne 'success' })
        if ($failed.Count -gt 0) {
            $failed | ForEach-Object { Write-Host "$($_.workflowName): $($_.conclusion) $($_.url)" }
            throw 'CI is not green. No release tag was created. Fix CI and resume.'
        }
        $signature = (@($runs | Sort-Object databaseId | ForEach-Object { "$($_.databaseId):$($_.status):$($_.conclusion)" }) -join ',')
        if ($core.Count -eq 1 -and @($runs | Where-Object { $_.status -ne 'completed' -or $_.conclusion -ne 'success' }).Count -eq 0) {
            if ($signature -eq $prior) { $stable++ } else { $stable = 1 }
            if ($stable -ge 2) { Write-Host "All observed main push workflows passed for $sha."; return }
        } else { $stable = 0 }
        $prior = $signature
        Write-Host "Waiting for exact-commit main CI ($sha): $($runs.Count) workflow(s)"
        Start-Sleep -Seconds 20
    }
    throw 'Timed out waiting for CI. No tag was created. Resume when checks are green.'
}

if ($PrepareOnly -and $Resume) { throw 'Use either -PrepareOnly or -Resume, not both.' }
$root = (Invoke-GitChecked @('rev-parse','--show-toplevel')).Trim()
Push-Location $root
try {
    Run 'gh' @('auth','status') | Out-Host
    $actual = ((Run 'gh' @('repo','view','--json','nameWithOwner','--jq','.nameWithOwner')) -join '').Trim()
    if ($actual -ine $repo) { throw "Wrong repository: $actual" }
    Assert-Clean
    Invoke-GitChecked @('switch','main') | Out-Host
    Invoke-GitChecked @('pull','--ff-only','origin','main') | Out-Host
    Assert-Clean
    $sha = Get-Head
    Assert-RemoteHead $sha
    if (@(Invoke-GitChecked @('ls-remote','--tags','origin',"refs/tags/$tag")).Count -gt 0) { throw "$tag already exists remotely. Do not recreate it." }
    if (@(Invoke-GitChecked @('tag','--list',$tag)).Count -gt 0) { throw "$tag already exists locally. Inspect it before continuing." }

    if (-not $Resume) {
        if ($sha -ne $base) { throw "Expected reviewed main $base, got $sha. Retarget the preparation changes; nothing has been edited." }
        # The Python block checks every replacement before writing anything.
        # Preserve line endings and UTF-8 bytes. No dependency or model downloads.
        $edit = @'
from pathlib import Path
import ast
import re
import sys
import tomllib

assert sys.version_info >= (3, 11), "Python 3.11+ is required"
updates = {}

def replace(path, replacements, *, prefix=None):
    p = Path(path)
    raw = p.read_bytes()
    source = raw.decode("utf-8")
    crlf = "\r\n" in source
    source = source.replace("\r\n", "\n")
    for old, new in replacements:
        if source.count(old) != 1:
            raise SystemExit(f"Expected unique exact source in {path}: {old!r}")
        source = source.replace(old, new, 1)
    if prefix is not None:
        source = prefix + source
    if p.suffix == ".py":
        ast.parse(source, filename=path)
    if p.name == "pyproject.toml":
        info = tomllib.loads(source)["project"]
        assert info["version"] == "1.6.0"
        assert "danceflow-vibeflow==0.3.0" in info["dependencies"]
    updates[p] = source.replace("\n", "\r\n" if crlf else "\n").encode("utf-8")

replace("examples/christmas-tat-continuous-pan/native_pan_sweep.py", [
    ("                if image.size == (SIDE, SIDE): emit_output(image)",
     "                if image.size == (SIDE, SIDE):\n                    emit_output(image)"),
])
replace("examples/christmas-tat-continuous-pan/swept_extension.py", [
    ("from pathlib import Path\n", ""),
    ("from framerudiments.raster_pan_atlas import Rect, viewport", "from framerudiments.raster_pan_atlas import Rect"),
    ("        l,t,r,b=max(0,int(np.ceil(x))),max(0,int(np.ceil(y))),min(w,int(np.floor(x+SIDE))),min(h,int(np.floor(y+SIDE)))",
     "        left,t,r,b=max(0,int(np.ceil(x))),max(0,int(np.ceil(y))),min(w,int(np.floor(x+SIDE))),min(h,int(np.floor(y+SIDE)))"),
    ("        if l>=r or t>=b:", "        if left>=r or t>=b:"),
    ("        small=anchor.image.resize((r-l,b-t),Image.Resampling.LANCZOS,box=(l-x,t-y,r-x,b-y))",
     "        small=anchor.image.resize((r-left,b-t),Image.Resampling.LANCZOS,box=(left-x,t-y,r-x,b-y))"),
    ("        sx=np.arange(l,r)+.5-x", "        sx=np.arange(left,r)+.5-x"),
    ("        view=data[t:b,l:r]", "        view=data[t:b,left:r]"),
])
replace("tests/test_raster_moves_monitor.py", [
    ("    upscale = lambda im: im.resize((im.width*2, im.height*2), Image.Resampling.NEAREST)",
     "    def upscale(im):\n        return im.resize((im.width*2, im.height*2), Image.Resampling.NEAREST)"),
    ("            u=float(np.clip((frame+offset)/(9*60),0,1)); a=u**3*(10+u*(-15+6*u))",
     "            u=float(np.clip((frame+offset)/(9*60),0,1))\n            a=u**3*(10+u*(-15+6*u))"),
    ("        z=2**i; w=1/z; x,y=anchor*(1-w)",
     "        z=2**i\n        w=1/z\n        x,y=anchor*(1-w)"),
])
replace("tests/test_raster_swept_detail.py", [
    ("    l,t,r,b=plan.parent_box", "    left,t,r,b=plan.parent_box"),
    ("    coverage=np.zeros((b-t,r-l),dtype=int)", "    coverage=np.zeros((b-t,r-left),dtype=int)"),
    ("        coverage[y-t:v-t,x-l:u-l]+=1", "        coverage[y-t:v-t,x-left:u-left]+=1"),
    ("        def __init__(self): self.up=self; self.calls=[]", "        def __init__(self):\n            self.up=self\n            self.calls=[]"),
    ("            self.calls.append((strength,prompt)); return image", "            self.calls.append((strength,prompt))\n            return image"),
])
replace("pyproject.toml", [
    ('version = "1.5.2"', 'version = "1.6.0"'),
    ('danceflow-vibeflow==0.2.0', 'danceflow-vibeflow==0.3.0'),
])
replace("src/framerudiments/__init__.py", [
    ('__version__ = "1.5.2"', '__version__ = "1.6.0"'),
])
notes = """# FrameRudiments 1.6.0

- Add procedural imagery and camera tools, including fractal families, orbit
  traps, cellular automata, planar maps, voxel fields and field choreography.
  See [procedural imagery](docs/procedural-imagery.md) and the
  [fractal library](docs/fractal-library.md).
- Expand registered raster detail, swept pan atlases, native parent crops,
  persistent depth compositing and zoom-out camera paths. Include reproducible
  Christmas Tat deep-zoom examples and supporting regressions.
  See [RasterMoves zoom](docs/rastermoves-zoom.md).
- Add procedural space-flight examples and gallery integration.
  See [space flythrough](docs/space-flythrough.md).
- Integrate FrameRudiments asset and bitmap publishing with its own VibeFlow
  producer; pin the published VibeFlow 0.3.0 transport.
  See [asset IPC](docs/asset-ipc.md).
- Correct lint errors in raster-pan examples and their tests without changing
  their intended numerical operations or coverage assertions.

"""
if not Path("RELEASE_NOTES.md").read_bytes().startswith(b"# FrameRudiments 1.5.2"):
    raise SystemExit("Unexpected release notes heading")
replace("RELEASE_NOTES.md", [], prefix=notes)
for p, data in updates.items():
    p.write_bytes(data)
    print(f"Updated {p}")
'@
        $edit | & python -
        if ($LASTEXITCODE -ne 0) { throw 'Release edits failed. Inspect git status before retrying.' }
        Run 'python' @('scripts/check_release_packages.py') | Out-Host
        Invoke-GitChecked @('diff','--check') | Out-Host
        Invoke-GitChecked @('diff','--stat') | Out-Host
        Invoke-GitChecked @('add','--','pyproject.toml','src/framerudiments/__init__.py','RELEASE_NOTES.md','examples/christmas-tat-continuous-pan/native_pan_sweep.py','examples/christmas-tat-continuous-pan/swept_extension.py','tests/test_raster_moves_monitor.py','tests/test_raster_swept_detail.py') | Out-Host
        Invoke-GitChecked @('commit','-m',"Prepare FrameRudiments $tag and fix raster CI") | Out-Host
        Invoke-GitChecked @('push','origin','main') | Out-Host
        $sha = Get-Head
        Assert-RemoteHead $sha
        Assert-Clean
    }
    # Both normal and resume paths must verify the exact version and dependency.
    $verify = @'
import tomllib
from pathlib import Path
p = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]
assert p["version"] == "1.6.0"
assert "danceflow-vibeflow==0.3.0" in p["dependencies"]
assert Path("RELEASE_NOTES.md").read_text(encoding="utf-8").startswith("# FrameRudiments 1.6.0\n")
'@
    $verify | & python -
    if ($LASTEXITCODE -ne 0) { throw 'Release metadata or VibeFlow dependency is incorrect.' }
    Run 'python' @('scripts/check_release_packages.py') | Out-Host
    Write-Host "Prepared $tag at $sha"
    Write-Host "https://github.com/$repo/actions?query=branch%3Amain"
    if ($PrepareOnly) { Write-Host 'No tag created. Run this script with -Resume after CI passes.'; return }
    Wait-MainCI $sha
    Assert-RemoteHead $sha
    if ((Get-Head) -ne $sha) { throw 'Local HEAD changed while waiting.' }
    Assert-Clean
    if (@(Invoke-GitChecked @('ls-remote','--tags','origin',"refs/tags/$tag")).Count -gt 0) { throw "$tag appeared remotely while waiting; refusing to replace it." }
    Invoke-GitChecked @('tag','-a',$tag,$sha,'-m',"FrameRudiments $tag") | Out-Host
    Invoke-GitChecked @('push','origin',"refs/tags/$tag") | Out-Host
    Write-Host "Tag $tag pushed at $sha. Full release qualification has been triggered."
    Write-Host "GitHub and PyPI publication are not confirmed until the release workflow succeeds."
    Write-Host "https://github.com/$repo/actions/workflows/release.yml"
    Write-Host "https://github.com/$repo/releases/tag/$tag"
} finally { Pop-Location }
