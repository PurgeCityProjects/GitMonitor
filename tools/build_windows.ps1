# Build the setup executable (external Python and gh prerequisites).
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Python,
    [Parameter(Mandatory=$true)][string]$OutputDirectory
)
$ErrorActionPreference='Stop'
$source=Split-Path -Parent $PSScriptRoot
$Python=[IO.Path]::GetFullPath($Python)
$pythonw=Join-Path (Split-Path -Parent $Python) 'pythonw.exe'
if(!(Test-Path -LiteralPath $Python -PathType Leaf) -or !(Test-Path -LiteralPath $pythonw -PathType Leaf)){throw 'Python and pythonw are required'}
$compiler=Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if(!(Test-Path -LiteralPath $compiler -PathType Leaf)){throw 'Windows .NET Framework C# compiler required'}
$out=[IO.Path]::GetFullPath($OutputDirectory)
if(!(Test-Path -LiteralPath $out)){[void][IO.Directory]::CreateDirectory($out)}
if(@(Get-ChildItem -LiteralPath $out -Force).Count -ne 0){throw 'Build output directory must be empty'}
$stage=Join-Path $out ('.build-'+[Guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($stage)
$oldTemp=$env:TEMP;$oldTmp=$env:TMP
try{
    $env:TEMP=$stage;$env:TMP=$stage;$env:PYTHONDONTWRITEBYTECODE='1'
    $payload=Join-Path $stage 'payload'
    [void][IO.Directory]::CreateDirectory((Join-Path $payload 'git_monitor'))
    foreach($name in @('__init__.py','__main__.py','config.py','github.py','icon.py','monitor.py','ui.py','theme.py','windows.py','worker.py','mobile_monitor.py','mobile_tls_windows.py','mobile_trust.py','mobile_storage.py')){
        Copy-Item -LiteralPath (Join-Path $source ('git_monitor\'+$name)) -Destination (Join-Path $payload ('git_monitor\'+$name))
    }
    [void][IO.Directory]::CreateDirectory((Join-Path $payload 'git_monitor\mobile_web'))
    foreach($name in @('index.html','app.css','app.js','manifest.webmanifest','sw.js')){
        Copy-Item -LiteralPath (Join-Path $source ('git_monitor\mobile_web\'+$name)) -Destination (Join-Path $payload ('git_monitor\mobile_web\'+$name))
    }
    Copy-Item -LiteralPath (Join-Path $source 'packaging\bootstrap.py') -Destination (Join-Path $payload 'bootstrap.py')
    foreach($name in @('README.md','LICENSE','NOTICE.md','BRANDING.md','PRIVACY.md','SIGNING.md','MOBILE.md')){
        Copy-Item -LiteralPath (Join-Path $source $name) -Destination (Join-Path $payload $name)
    }
    $icon=Join-Path $payload 'git-monitor.ico'
    $brand=Join-Path $stage 'Brand.cs'
    $versionSource=Join-Path $stage 'ReleaseVersion.cs'
    $brandDialog=Join-Path $source 'packaging\BrandDialog.cs'
    Push-Location $source
    try{
        $version=(& $Python -B -c "from git_monitor import __version__; print(__version__)").Trim()
        if($LASTEXITCODE -ne 0 -or $version -notmatch '^([0-9]{1,4})\.([0-9]{1,4})\.([0-9]{1,4})(?:(a|b|rc)([0-9]{1,4}))?$'){throw 'Invalid product version'}
        $major=$Matches[1];$minor=$Matches[2];$patch=$Matches[3]
        $revision=0
        if($Matches[4]){$revision=[int]$Matches[5]}
        $assembly="$major.$minor.$patch.0"
        $fileVersion="$major.$minor.$patch.$revision"
        $generated='namespace PurgeCity.GitMonitor { internal static class ReleaseVersion { public const string Text = "'+$version+'"; public const string Assembly = "'+$assembly+'"; public const string File = "'+$fileVersion+'"; } }'
        [IO.File]::WriteAllText($versionSource,$generated,[Text.UTF8Encoding]::new($false))
        & $Python -B -m git_monitor.theme --csharp $brand
        if($LASTEXITCODE -ne 0){throw 'Shared palette generation failed'}
        & $Python -B -m git_monitor.icon $icon
        if($LASTEXITCODE -ne 0){throw 'Icon generation failed'}
    }finally{Pop-Location}
    & $Python -B (Join-Path $source 'tools\verify_windows_icon.py') $icon
    if($LASTEXITCODE -ne 0){throw 'Native icon verification failed'}
    $product=Join-Path $source 'packaging\Product.cs'
    $package=Join-Path $source 'packaging\Package.cs'
    $shortcut=Join-Path $source 'packaging\Shortcut.cs'
    $launcher=Join-Path $payload 'Git Monitor.exe'
    & $compiler /nologo /target:winexe /platform:x64 /optimize+ "/out:$launcher" "/win32icon:$icon" /reference:System.Windows.Forms.dll /reference:System.Drawing.dll $versionSource $brand $brandDialog $product (Join-Path $source 'packaging\Launcher.cs')
    if($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $launcher)){throw 'Launcher compilation failed'}
    $zip=Join-Path $stage 'payload.zip'
    & $Python -I -B -c "import sys,zipfile,pathlib; root=pathlib.Path(sys.argv[1]); z=zipfile.ZipFile(sys.argv[2],'w',zipfile.ZIP_DEFLATED); [z.write(p,p.relative_to(root).as_posix()) for p in sorted(root.rglob('*')) if p.is_file()]; z.close()" $payload $zip
    if($LASTEXITCODE -ne 0){throw 'Package payload creation failed'}
    $setup=Join-Path $stage 'Git Monitor Setup.exe'
    & $compiler /nologo /target:winexe /platform:x64 /optimize+ "/out:$setup" "/win32icon:$icon" "/resource:$zip,GitMonitor.Payload" /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll $versionSource $brand $brandDialog $product $package $shortcut (Join-Path $source 'packaging\Setup.cs')
    if($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $setup)){throw 'Setup compilation failed'}
    $test=Join-Path $stage 'PackageTests.exe'
    & $compiler /nologo /target:exe /platform:x64 /optimize+ "/out:$test" "/resource:$zip,GitMonitor.Payload" /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll $versionSource $product $package $shortcut (Join-Path $source 'packaging\PackageTests.cs')
    if($LASTEXITCODE -ne 0){throw 'Package test compilation failed'}
    & $test (Join-Path $stage 'test-sandbox') $pythonw
    if($LASTEXITCODE -ne 0){throw 'Package lifecycle qualification failed'}
    foreach($entry in @($launcher,$setup)){
        $info=[Diagnostics.FileVersionInfo]::GetVersionInfo($entry)
        if($info.ProductVersion -ne $version -or $info.FileVersion -ne $fileVersion){throw 'Executable version metadata differs from source'}
        $bytes=[IO.File]::ReadAllBytes($entry)
        $pe=[BitConverter]::ToInt32($bytes,60)
        if([BitConverter]::ToUInt32($bytes,$pe) -ne 0x4550 -or [BitConverter]::ToUInt16($bytes,$pe+24+68) -ne 2){throw 'Expected Windows GUI executable'}
        if([BitConverter]::ToUInt16($bytes,$pe+4) -ne 0x8664){throw 'Expected x64 executable'}
        & $Python -B (Join-Path $source 'tools\verify_pe_icon.py') $entry $icon
        if($LASTEXITCODE -ne 0){throw 'Embedded icon verification failed'}
    }
    $final=Join-Path $out 'Git Monitor Setup.exe'
    [IO.File]::Move($setup,$final)
    $digest=(Get-FileHash -LiteralPath $final -Algorithm SHA256).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText((Join-Path $out 'SHA256SUMS.txt'),$digest+'  Git Monitor Setup.exe'+[Environment]::NewLine,[Text.UTF8Encoding]::new($false))
    Write-Host ('GIT_MONITOR_WINDOWS_SETUP_PASS|bytes='+((Get-Item -LiteralPath $final).Length)+'|sha256='+$digest+'|unsigned|x64')
}finally{
    $env:TEMP=$oldTemp;$env:TMP=$oldTmp
    if(Test-Path -LiteralPath $stage){Remove-Item -LiteralPath $stage -Recurse -Force}
}
