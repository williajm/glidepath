# Windows Nuitka builds

The binary bundles Glidepath, Python, PySide6, icons and the UK data.
Users do not need Python or uv to run the result. From v1.1.0,
tagged GitHub Releases include a portable Windows x64 executable.
From v1.4.0 the same executable also ships in a per-user installer.
PyPI continues to receive the wheel and sdist.

## Build on Windows

Use a native Windows checkout on a local drive, uv, and Visual Studio 2022
or newer with the **Desktop development with C++** workload. Build tools
are needed only on the developer's machine. Use the repository's pinned
Python and locked dependencies:

```powershell
$env:UV_PROJECT_ENVIRONMENT = '.venv-win'
Remove-Item Env:UV_EXCLUDE_NEWER -ErrorAction SilentlyContinue
uv sync --locked --no-dev --group binary
uv run --locked --no-dev --group binary python scripts/build_binary.py
```

This produces `build/nuitka/glidepath_binary.dist/glidepath.exe` plus its
supporting files. Keep that entire folder together. With GNU Make installed,
`make binary` runs the same build (and includes the normal development tools).
The `binary` dependency group is optional and never installed by end users
installing Glidepath from PyPI. Add or update it only through `make deps`.
It also includes Nuitka's source-build requirements, `setuptools` and `wheel`.
uv builds only Nuitka without build isolation, after installing those locked
requirements. This makes the existing age check and all-groups audit cover
the build tools actually used, including their transitive dependencies.

Test the folder bundle before producing a single file:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test_binary.ps1 `
    -Executable build/nuitka/glidepath_binary.dist/glidepath.exe `
    -Report build/nuitka/smoke-standalone.json
```

The test copies the build to a temporary directory, removes Python and venv
paths from its environment, and runs the actual executable. It loads the
packaged data and artwork, projects an example, saves and reloads the plan,
compares serial Monte Carlo results with results from two spawned workers,
and renders the main window using Qt's offscreen platform. It does not touch
your saved plans or normal app settings. A timeout catches worker-spawn loops.

## Produce a single executable

Once the folder passes:

```powershell
uv run --locked --no-dev --group binary python scripts/build_binary.py --mode onefile
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test_binary.ps1 `
    -Executable build/nuitka/glidepath.exe `
    -Report build/nuitka/smoke-onefile.json
```

Or build with `make binary BINARY_MODE=onefile`. The result is
`build/nuitka/glidepath.exe`: double-click it to launch. Nuitka extracts its
bundled dependencies to a temporary location at startup. It is a runnable
app, not an installer; it does not add shortcuts or update itself.

The executable embeds `src/glidepath/gui/assets/glidepath.ico`, containing
the existing PNG artwork at 16, 24, 32, 48, 64, 128 and 256 pixels. Its path
is configured by `windows-icon` in `pyproject.toml`.

Both bundle formats include `third-party-licences/`, with upstream Python,
Qt/PySide/Shiboken and Nuitka runtime licences and attribution notices.
The release also attaches `glidepath-X.Y.Z-third-party-licences.zip` so these
can be read without launching or extracting the executable. Its README
records the component versions, original sources and update procedure.
The notices are scoped to the Windows bundle. They omit other platforms,
Qt test/build tools and unused licence templates; common terms are retained
once with the relevant component copyrights. Recheck this selection if the
bundled modules or plugins change.
Refresh these notices when changing Python, PySide6 or Nuitka. Qt Charts
is GPLv3; its terms are included alongside the other runtime licences.

Executables are not yet Authenticode-signed. Windows may show a SmartScreen "unrecognised
app" warning; dismissing it can be remembered locally for that file.
Signing releases with a trusted publisher identity is separate from
embedding an icon or adding an installer. Signing helps establish publisher
reputation, but does not guarantee that new downloads avoid the warning.
See [Microsoft's SmartScreen guidance](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation).

Normal launches still show the first-run disclaimer. Before sharing a build,
also launch it normally and check the disclaimer, native window, file dialogs,
charts, and a full Monte Carlo run on a Windows machine without Python. The
automated smoke test complements that check; clearing PATH does not remove
software installed on the build machine.

## Windows installer

The Windows 2025 runner includes Inno Setup 6. The installer packages
the tested portable EXE as `%LOCALAPPDATA%\Programs\Glidepath\glidepath.exe`.
It adds a Start menu shortcut and an Installed apps entry for the current
user. Keep the Inno Setup AppId and installed filename stable for upgrades.
The installer owns just the application and its integration files.
Plans and settings are left in place.

For a local build, first smoke-test the single executable above. With
Inno Setup 6.3 or later installed, run these commands from the repository
root on Windows.

```powershell
$version = uv run --locked python -c "import glidepath; print(glidepath.__version__)"
New-Item -ItemType Directory -Force -Path windows-release | Out-Null
Copy-Item build/nuitka/glidepath.exe "windows-release/glidepath-$version-windows-x64.exe"
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" "/DAppVersion=$version" scripts/glidepath.iss
```

The resulting `windows-release/glidepath-X.Y.Z-windows-x64-setup.exe`
requires no administrator prompt. On a disposable Windows account, check
the wizard, launch from Start, save a plan, upgrade and reopen the plan,
then uninstall through Settings and check the plan is still there.

The automated installer test runs only on clean GitHub-hosted Windows
runners. It installs a previous test version, upgrades it, compares
the installed file hash with the portable EXE, checks the shortcut and
registration, then removes the app and checks a sample plan survived.
PRs use a small placeholder file. Tagged builds use the tested app.

## Tagged releases in GitHub Actions

The **Release** workflow runs when a `vX.Y.Z` tag is pushed. It validates
the tag against `main`, the project version and the changelog, and builds
the Python packages before starting the Windows job. That job builds and
tests the folder bundle first, then builds and tests the single executable
using its final filename, `glidepath-X.Y.Z-windows-x64.exe`. The smoke report's
version must match the tag. The installer must also pass the Windows
checks above before publication.

After both builds pass and the existing PyPI environment approval is given,
the workflow publishes only the wheel and sdist to PyPI. It then attaches
those files, the installer, portable EXE and licence ZIP to the GitHub Release, with
build provenance covering each asset. This is separate from Windows code signing.
Build diagnostics remain available as an Actions artifact.

Ordinary pushes and PRs do not compile binaries. There is no separate manual
binary workflow; use the local commands above for packaging experiments.

Build options live in `[tool.glidepath.binary]` in `pyproject.toml`; compiler
output and the compilation report live under `build/nuitka/`. The build uses
the installed MSVC toolchain. It downloads Dependency Walker 2.2.6000 from
its official site, verifies the SHA-256 pinned in `pyproject.toml`, and
keeps it in a build-only cache. Other automatic tool downloads are declined.

After a successful release, Pages reads the latest published asset names
from GitHub and rebuilds the static download links. The main button uses
the portable EXE until a setup file ships. To preview those links locally,
run `gh api repos/williajm/glidepath/releases/latest | python3 scripts/site_downloads.py`.
Code signing and automatic updates remain follow-up work.

References: [Nuitka distribution modes](https://nuitka.net/user-documentation/use-cases.html),
[compiler requirements](https://nuitka.net/user-documentation/user-manual.html).
