$ErrorActionPreference = 'Stop'
$archive = Join-Path $env:RUNNER_TEMP 'ffmpeg-9.0.1-shared.zip'
$install = Join-Path $env:RUNNER_TEMP 'ffmpeg-9.0.1-shared'
$url = 'https://github.com/GyanD/codexffmpeg/releases/download/9.0.1/ffmpeg-9.0.1-full_build-shared.zip'
$expected = '6fd54b3b4f49117a307877b570f5e1659090f178973298658b41f5c559b5b5ab'
curl.exe --fail --location --retry 5 --retry-all-errors --output $archive $url
if ($LASTEXITCODE -ne 0) {
  throw "FFmpeg download failed with exit code $LASTEXITCODE"
}
$actual = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actual -ne $expected) {
  throw "FFmpeg archive SHA-256 mismatch: expected $expected, got $actual"
}
Expand-Archive -LiteralPath $archive -DestinationPath $install
$ffmpeg = (Get-ChildItem -LiteralPath $install -Recurse -Filter ffmpeg.exe | Select-Object -First 1).FullName
$ffprobe = (Get-ChildItem -LiteralPath $install -Recurse -Filter ffprobe.exe | Select-Object -First 1).FullName
foreach ($executable in @($ffmpeg, $ffprobe)) {
  if (-not (Test-Path -LiteralPath $executable -PathType Leaf)) {
    throw "Pinned FFmpeg archive did not provide an executable: $executable"
  }
}
"FRAMERUDIMENTS_TEST_FONT=C:\Windows\Fonts\arialbd.ttf" >> $env:GITHUB_ENV
"FRAMERUDIMENTS_FFMPEG=$ffmpeg" >> $env:GITHUB_ENV
"FRAMERUDIMENTS_FFPROBE=$ffprobe" >> $env:GITHUB_ENV
(Split-Path $ffmpeg -Parent) >> $env:GITHUB_PATH
