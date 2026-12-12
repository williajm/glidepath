# Exercise a pre-built installer on a disposable hosted runner.
# PRs supply a test file. Releases supply the smoke-tested portable EXE.
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version
)

$ErrorActionPreference = 'Stop'
$compiler = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
$folder = Join-Path $env:LOCALAPPDATA 'Programs\Glidepath'
$installed = Join-Path $folder 'glidepath.exe'
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Glidepath.lnk'
$registration = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\williajm.Glidepath_is1'
$staging = (Resolve-Path 'windows-release').Path
$portable = Join-Path $staging "glidepath-$Version-windows-x64.exe"
$oldVersion = '0.0.1'
$oldPortable = Join-Path $staging "glidepath-$oldVersion-windows-x64.exe"

if ($env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or (Test-Path $folder) -or
    (Test-Path $shortcut) -or (Test-Path $registration) -or (Test-Path $oldPortable)) {
    throw 'The installer test requires a clean GitHub-hosted Windows runner.'
}

function Invoke-SilentSetup([string]$Executable) {
    $process = Start-Process -FilePath $Executable -ArgumentList @(
        '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'
    ) -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        throw "$Executable exited with code $($process.ExitCode)"
    }
}

function Install-TestVersion([string]$Number, [string]$Output) {
    Invoke-SilentSetup (Join-Path $Output "glidepath-$Number-windows-x64-setup.exe")
    if ((Get-ItemPropertyValue $registration DisplayVersion) -ne $Number) {
        throw "Missing or incorrect Installed apps entry for $Number"
    }
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
    if ($link.TargetPath -ne $installed) { throw 'Incorrect Start menu shortcut' }
}

# Keep the previous installer outside the release assets. Only its test payload
# briefly lives alongside the new version, and must be gone before uploading.
try {
    Set-Content -LiteralPath $oldPortable -Value 'Old application payload'
    & $compiler /Q "/DAppVersion=$oldVersion" "/O$env:RUNNER_TEMP" scripts/glidepath.iss
    if ($LASTEXITCODE -ne 0) { throw 'Could not build the upgrade fixture' }
} finally {
    Remove-Item -LiteralPath $oldPortable
}
Install-TestVersion $oldVersion $env:RUNNER_TEMP
$plan = Join-Path $folder 'sample.glidepath.json'
Set-Content -LiteralPath $plan -Value '{"example":true}' -NoNewline

Install-TestVersion $Version $staging
if ((Get-FileHash $installed).Hash -ne (Get-FileHash $portable).Hash) {
    throw 'Upgrade did not install the exact portable executable'
}
Invoke-SilentSetup (Join-Path $folder 'unins000.exe')
if ((Test-Path $installed) -or (Test-Path $shortcut) -or (Test-Path $registration)) {
    throw 'Uninstall left the app, shortcut or Installed apps entry behind'
}
if ((Get-Content -LiteralPath $plan -Raw) -ne '{"example":true}') {
    throw 'Upgrade or uninstall changed a user file'
}
Write-Output "Glidepath $Version passed installation, upgrade and removal checks."
