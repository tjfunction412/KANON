<#
.SYNOPSIS
  Build KANON into a standalone Windows folder with PyInstaller,
  then smoke-test the result.

.DESCRIPTION
  Produces build\dist\KANON\KANON.exe (--onedir: onefile
  unpacks itself to a temp folder on every launch, which makes a 60 MB
  scientific stack start slowly).

  After building it runs the .exe with --selftest, which measures a generated
  file and writes selftest.txt. That is the check that matters: a windowed
  build has no console, so a missing numpy/scipy/soundfile/matplotlib DLL
  would otherwise show up only as a window that never appears.

.PARAMETER Console
  Build with a console window attached. Useful when the self-test fails and
  you want to see the traceback live.

.PARAMETER SkipTest
  Build only, do not run the smoke test.

.EXAMPLE
  .\build\build.ps1
  .\build\build.ps1 -Console
#>
[CmdletBinding()]
param(
    [switch]$Console,
    [switch]$SkipTest
)

$ErrorActionPreference = "Stop"

# Windows PowerShell 5.1 wraps every stderr line from a native exe in an
# ErrorRecord, and with ErrorActionPreference=Stop that turns PyInstaller's
# ordinary INFO logging into a terminating error. Native calls therefore go
# through this helper, which judges success by exit code alone.
function Invoke-Native {
    param([string]$Exe, [string[]]$Arguments)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $Exe @Arguments
        return $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
}

$root = Split-Path -Parent $PSScriptRoot
$buildDir = Join-Path $root "build"
$distDir = Join-Path $buildDir "dist"
$workDir = Join-Path $buildDir "work"
$appName = "KANON"
$entry = Join-Path $root "app\main.py"

Write-Host "KANON build" -ForegroundColor Cyan
Write-Host "  root:  $root"
Write-Host "  entry: $entry"

# --- prerequisites -----------------------------------------------------------
if ((Invoke-Native "python" @("-c", "import PyInstaller")) -ne 0) {
    Write-Host "  installing pyinstaller..." -ForegroundColor Yellow
    if ((Invoke-Native "python" @("-m", "pip", "install", "pyinstaller")) -ne 0) {
        throw "could not install pyinstaller"
    }
}

foreach ($module in @("numpy", "scipy", "soundfile", "pyloudnorm",
                      "matplotlib", "customtkinter")) {
    if ((Invoke-Native "python" @("-c", "import $module")) -ne 0) {
        throw "missing dependency: $module"
    }
}

# librosa must not be a dependency: it drags in numba and llvmlite and would
# add well over 100 MB to the build. If it ever gets imported, fail loudly.
$librosaHits = Select-String -Path (Join-Path $root "core\*.py"),
                                   (Join-Path $root "report\*.py"),
                                   (Join-Path $root "app\*.py") `
                             -Pattern "^\s*(import|from)\s+librosa" -ErrorAction SilentlyContinue
if ($librosaHits) { throw "librosa is imported somewhere; it is not a dependency of this build" }

# --- build -------------------------------------------------------------------
$windowMode = if ($Console) { "--console" } else { "--windowed" }

# Modules this app never imports. Most are here because PyInstaller's static
# analysis follows optional "try: import <big thing>" branches inside numpy,
# scipy and fontTools: with whatever else happens to be installed on the build
# machine, an unfiltered build came out at 619 MB, most of it torch and
# pyarrow that are never touched at runtime. The exe self-test below is what
# proves the list is safe.
$neverImported = @(
    "librosa", "numba", "llvmlite",              # deliberately not a dependency
    "torch", "torchvision", "torchaudio", "torchgen",
    "pyarrow", "pandas", "sklearn", "scikit_learn", "statsmodels", "seaborn",
    "tensorflow", "jax", "jaxlib", "cupy", "dask", "sympy", "h5py",
    "PyQt5", "PyQt6", "PySide2", "PySide6", "wx", "gtk",
    "IPython", "ipykernel", "jupyter", "notebook", "nbconvert",
    "pytest", "sphinx", "docutils", "setuptools_scm"
)
$excludes = $neverImported | ForEach-Object { "--exclude-module"; $_ }

# Drag-and-drop is optional, so tkinterdnd2 is collected only when it is
# installed. collect-all rather than collect-data: each platform folder holds a
# loadable .dll beside its .tcl files, and collect-data skips shared libraries
# by design. tkinterdnd2 looks for them relative to its own __file__, which is
# where these land.
$withDnd = (Invoke-Native "python" @("-c", "import tkinterdnd2")) -eq 0
$dndArgs = if ($withDnd) { @("--collect-all", "tkinterdnd2") } else { @() }
Write-Host "  drag-and-drop: $(if ($withDnd) { 'tkinterdnd2 found' } else { 'no tkinterdnd2, leaving it out' })"

$pyinstallerArgs = @(
    "--noconfirm", "--clean",
    "--onedir",
    $windowMode,
    "--name", $appName,
    "--distpath", $distDir,
    "--workpath", $workDir,
    "--specpath", $buildDir,
    "--paths", $root,
    # customtkinter ships its themes and assets as data files; without this the
    # exe starts and then dies looking for dark-blue.json.
    "--collect-data", "customtkinter",
    "--hidden-import", "soundfile",
    "--hidden-import", "pyloudnorm",
    "--hidden-import", "scipy.signal",
    # savefig(format="svg") loads this backend at runtime, so PyInstaller never
    # sees it statically and the packaged app dies when it writes an album page.
    "--hidden-import", "matplotlib.backends.backend_svg",
    $dndArgs,
    $excludes,
    $entry
) | ForEach-Object { $_ }

Write-Host "  running pyinstaller..." -ForegroundColor Cyan
$code = Invoke-Native "python" (@("-m", "PyInstaller") + $pyinstallerArgs)
if ($code -ne 0) { throw "pyinstaller failed (exit $code)" }

$exe = Join-Path $distDir "$appName\$appName.exe"
if (-not (Test-Path $exe)) { throw "expected $exe to exist" }

$sizeMb = [math]::Round(((Get-ChildItem (Join-Path $distDir $appName) -Recurse |
    Measure-Object -Property Length -Sum).Sum / 1MB), 1)
Write-Host "  built: $exe  ($sizeMb MB)" -ForegroundColor Green

# --- smoke test --------------------------------------------------------------
if ($SkipTest) {
    Write-Host "  smoke test skipped (-SkipTest)" -ForegroundColor Yellow
    exit 0
}

$testDir = Join-Path $buildDir "smoketest"
if (Test-Path $testDir) { Remove-Item $testDir -Recurse -Force }
New-Item -ItemType Directory -Path $testDir | Out-Null

Write-Host "  running the built exe with --selftest..." -ForegroundColor Cyan
$proc = Start-Process -FilePath $exe -ArgumentList @("--selftest", $testDir) `
    -PassThru -Wait
$resultFile = Join-Path $testDir "selftest.txt"

if (-not (Test-Path $resultFile)) {
    throw "the exe produced no selftest.txt (exit code $($proc.ExitCode)) - " +
          "rebuild with -Console to see the traceback"
}

$result = Get-Content $resultFile -Raw
if ($result -notmatch "^ok") {
    Write-Host $result -ForegroundColor Red
    throw "self-test failed inside the built exe"
}

# tkinterdnd2 finds its Tcl library beside its own __file__, so collecting the
# Python module without that folder gives a build where every drop is silently
# ignored. The self-test reports what actually shipped.
$dragdrop = ($result.Split("`n") | Where-Object { $_ -match "^dragdrop " })
if ($withDnd -and ($dragdrop -notmatch "^dragdrop tkinterdnd2 \+ tkdnd")) {
    throw "tkinterdnd2 went into the build but its tkdnd library did not: $dragdrop"
}

$report = Join-Path $testDir "selftest__report.html"
$album = Join-Path $testDir "selftest__album.html"
foreach ($f in @($report, $album)) {
    if (-not (Test-Path $f)) { throw "expected $f" }
    if ((Get-Item $f).Length -lt 20000) { throw "$f looks too small to hold its plots" }
}

Write-Host "  self-test passed:" -ForegroundColor Green
$result.Trim().Split("`n") | ForEach-Object { Write-Host "    $_" }
Write-Host ""
Write-Host "Hand-over checklist:" -ForegroundColor Cyan
Write-Host "  1. Copy the whole $appName folder, not just the .exe."
Write-Host "  2. Launch it on a machine with no Python installed."
Write-Host "  3. Add a track and a reference, press Run analysis, open the report."
