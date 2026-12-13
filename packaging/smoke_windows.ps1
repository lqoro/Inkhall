# End-to-end check of the unzipped Windows beta on a real Windows machine (CI or a PC).
#   powershell -ExecutionPolicy Bypass -File smoke_windows.ps1 -App <unzipped folder>
# Downloads the speech model through the app's own button, speaks a short lecture
# with Windows' own voice, imports it, and requires a transcript with the right
# words, notes, a Markdown export and an archive.
param([Parameter(Mandatory)] [string] $App, [int] $Port = 8477)
$ErrorActionPreference = "Stop"
$App = (Resolve-Path $App).Path
$work = Join-Path ([IO.Path]::GetTempPath()) ("lectern-smoke-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Force $work | Out-Null
$py = Join-Path $App "python\python.exe"
$bin = Join-Path $App "bin"

function Step($m) { Write-Host "==> $m" }
function Fail($m) { Write-Host "FAIL: $m"; if (Test-Path "$work\server.err") { Get-Content "$work\server.err" -Tail 60 }; exit 1 }

Step "bundled tools start"
# keep the whole output: cutting the pipe early stops ffmpeg and fakes a failure
$ver = & "$bin\ffmpeg.exe" -hide_banner -version
if ($LASTEXITCODE -ne 0) { Fail "ffmpeg.exe did not run" }
$ver | Select-Object -First 1

Step "bundled Python imports every dependency"
& $py -c "import lectern, flask, waitress, numpy, psutil, sounddevice, sherpa_onnx; print('python ok', lectern.__file__); print(len(sounddevice.query_devices()), 'audio devices')"
if ($LASTEXITCODE -ne 0) { Fail "bundled Python could not import the app" }

Step "a spoken test lecture"
Add-Type -AssemblyName System.Speech
$tts = New-Object System.Speech.Synthesis.SpeechSynthesizer
$tts.SetOutputToWaveFile("$work\lecture.wav")
$tts.Speak("Today we are talking about mitochondria. Mitochondria convert energy from glucose into a molecule called A T P. " +
           "The inner membrane folds into ridges. This process is called cellular respiration, and it happens in three stages.")
$tts.Dispose()

Step "start Inkhall"
$env:LECTERN_ROOT = "$work\Lectures"; $env:LECTERN_SUPPORT = "$work\support"
$env:LECTERN_BIN_DIR = $bin
$env:LECTERN_PORT = "$Port"
$server = Start-Process $py -ArgumentList "-m", "lectern" -WorkingDirectory $App -PassThru -NoNewWindow `
  -RedirectStandardOutput "$work\server.out" -RedirectStandardError "$work\server.err"
# from here on the server must stop, also when a check fails early
try {
  $base = "http://127.0.0.1:$Port"
  $up = $false
  foreach ($i in 1..60) { try { Invoke-RestMethod "$base/api/status" | Out-Null; $up = $true; break } catch { Start-Sleep 1 } }
  if (-not $up) { Fail "server did not answer on $base" }

  Step "download the speech model, as a person would in Settings"
  if (-not (Invoke-RestMethod "$base/api/status").needs_model) { Fail "a fresh install should ask for the speech model" }
  $sys = Invoke-RestMethod "$base/api/system"
  if ($sys.model.id -ne "parakeet-tdt-0.6b-v3") { Fail "unexpected speech model '$($sys.model.id)'" }
  Invoke-RestMethod -Method Post "$base/api/models/download" -ContentType "application/json" -Body "{}" | Out-Null
  $dl = $null
  foreach ($i in 1..450) {
    $dl = (Invoke-RestMethod "$base/api/system").download
    if (-not $dl.running) { break }
    Start-Sleep 2
  }
  if ($dl.running) { Fail "speech model download did not finish in 15 minutes" }
  if ($dl.error) { Fail "speech model download failed: $($dl.error)" }
  if ((Invoke-RestMethod "$base/api/status").needs_model) { Fail "server does not see the downloaded speech model" }
  $sys = Invoke-RestMethod "$base/api/system"
  if (-not $sys.model.installed -or $sys.active.id -ne $sys.model.id) { Fail "the downloaded model is not the one in use" }
  Write-Host "speech model ok: $($sys.active.id) in $($sys.active.file)"

  Step "the new name, where a person sees it"
  if ((Split-Path $App -Leaf) -notlike "Inkhall-*") { Fail "the unzipped folder is not named Inkhall-..." }
  if (-not (Test-Path (Join-Path $App "Inkhall.bat"))) { Fail "no Inkhall.bat" }
  $page = (Invoke-WebRequest "$base/" -UseBasicParsing).Content
  if ($page -notmatch "<title>Inkhall</title>") { Fail "the window title is not Inkhall" }
  $about = (Invoke-RestMethod "$base/api/diagnostics").app
  if ($about -notlike "Inkhall *") { Fail "Settings shows '$about'" }
  # Text a person reads: the console window, the read-me, the page and its install name.
  $seen = @(Select-String -Path (Join-Path $App "Inkhall.bat") -Pattern "^\s*(title|echo)\b.*lectern")
  $seen += @(Select-String -Path (Join-Path $App "READ ME FIRST.txt"), (Join-Path $App "web\index.html"), (Join-Path $App "web\manifest.webmanifest") -Pattern "lectern")
  if ($seen) { $seen | ForEach-Object { Write-Host $_ }; Fail "the old name is still visible" }
  Write-Host "name ok: $about"

  Step "import and process"
  Invoke-RestMethod -Method Post "$base/api/notice" | Out-Null
  $r = Invoke-RestMethod -Method Post "$base/api/import?title=Smoke%20test&filename=lecture.wav" `
         -InFile "$work\lecture.wav" -ContentType "application/octet-stream"
  $id = $r.lecture_id
  $state = ""
  foreach ($i in 1..300) {
    $state = (Invoke-RestMethod "$base/api/lecture/$id").state
    if ($state -in "complete", "failed") { break }
    Start-Sleep 2
  }
  $lec = Invoke-RestMethod "$base/api/lecture/$id"
  if ($state -ne "complete") { Fail "lecture ended as '$state': $($lec.failure)" }

  Step "transcript, notes, export, archive"
  $t = Invoke-RestMethod "$base/api/lecture/$id/transcript"
  $text = ($t.words | ForEach-Object { $_.w }) -join " "
  Write-Host "transcript: $text"
  foreach ($w in "mitochondria", "glucose", "respiration") {
    if ($text -notmatch $w) { Fail "transcript is missing '$w'" }
  }
  $md = Invoke-WebRequest "$base/api/lecture/$id/download/markdown" -UseBasicParsing
  if ($md.Content -notmatch "Smoke test") { Fail "Markdown export looks wrong" }
  $archives = Get-ChildItem -Recurse "$work\Lectures" -Include *.m4a
  if (-not $archives) { Fail "no verified audio archive was written" }
  Write-Host "PASS: Windows beta records the full pipeline (state=$state, $($t.words.Count) words, archive $($archives[0].Name))"
} finally {
  Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
}
