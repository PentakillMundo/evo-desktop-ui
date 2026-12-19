[CmdletBinding()]
param(
    [string]$PythonInstaller,
    [switch]$SkipStartup
)
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'This setup is for Windows.' }

$runtime = Join-Path $PSScriptRoot '.runtime'
$python = Join-Path $runtime 'python.exe'
$venv = Join-Path $PSScriptRoot '.venv'
$boardPython = Join-Path $venv 'Scripts\python.exe'
$boardPythonw = Join-Path $venv 'Scripts\pythonw.exe'
$board = Join-Path $PSScriptRoot 'board.py'
if (-not (Test-Path -LiteralPath $board -PathType Leaf)) { throw 'board.py is missing.' }

if (-not (Test-Path -LiteralPath $boardPython -PathType Leaf)) {
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        if ($PythonInstaller) {
            $installer = (Resolve-Path -LiteralPath $PythonInstaller).Path
        } else {
            $architecture = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
            $platform = switch ($architecture) {
                'AMD64' { 'amd64' }
                'ARM64' { 'arm64' }
                default { throw "Unsupported Windows architecture: $architecture" }
            }
            $version = '3.14.11'
            $file = "python-$version-$platform.exe"
            $installer = Join-Path $env:TEMP $file
            Write-Host "Downloading Python $version from python.org..."
            try {
                Invoke-WebRequest -UseBasicParsing -Uri "https://www.python.org/ftp/python/$version/$file" -OutFile $installer -TimeoutSec 25
            } catch {
                throw "Python download failed. Retry on a connection that can reach python.org or pass -PythonInstaller with an official Windows installer. $($_.Exception.Message)"
            }
        }
        $signature = Get-AuthenticodeSignature -LiteralPath $installer
        if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'CN=Python Software Foundation(?:,|$)') {
            throw "Expected a valid Python Software Foundation signature on $installer."
        }
        $arguments = @('/passive', '/norestart', 'InstallAllUsers=0',
            ('TargetDir="{0}"' -f $runtime), 'PrependPath=0', 'Include_launcher=0',
            'AssociateFiles=0', 'Shortcuts=0', 'Include_pip=1', 'Include_test=0',
            'Include_doc=0', 'Include_tcltk=0')
        $result = Start-Process -FilePath $installer -ArgumentList $arguments -Wait -PassThru -WindowStyle Hidden
        if ($result.ExitCode -notin 0, 3010 -or -not (Test-Path -LiteralPath $python -PathType Leaf)) {
            throw "Python setup exited with $($result.ExitCode). Expected $python."
        }
    }
    & $python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the board virtual environment.' }
}

& $boardPython -m pip install --disable-pip-version-check --retries 2 --timeout 15 -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Could not install the board dependencies. Check access to pypi.org and files.pythonhosted.org, then rerun setup.' }

$priorPlatform = $env:QT_QPA_PLATFORM
try {
    $env:QT_QPA_PLATFORM = 'offscreen'
    & $boardPython $board --self-check
    if ($LASTEXITCODE -ne 0) { throw 'The board failed its offscreen rendering check.' }
} finally {
    $env:QT_QPA_PLATFORM = $priorPlatform
}

if (-not $SkipStartup) {
    $startup = [Environment]::GetFolderPath('Startup')
    if (-not $startup -or -not (Test-Path -LiteralPath $startup -PathType Container)) {
        throw 'The current-user Startup folder is unavailable.'
    }
    $shortcutPath = Join-Path $startup 'Evo Desktop UI.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = $boardPythonw
    $shortcut.Arguments = '"{0}" --startup' -f $board
    $shortcut.WorkingDirectory = $PSScriptRoot
    $shortcut.Description = 'Start Evo Desktop UI on sign-in'
    $shortcut.Save()
    $saved = $shell.CreateShortcut($shortcutPath)
    if (-not (Test-Path -LiteralPath $shortcutPath) -or $saved.TargetPath -ine $boardPythonw -or $saved.Arguments -cne $shortcut.Arguments) {
        throw 'Could not verify the sign-in shortcut.'
    }
    Write-Host "Windows sign-in startup enabled: $shortcutPath"
}
Write-Host 'Setup complete. Run start-board.cmd to open the board now.'
