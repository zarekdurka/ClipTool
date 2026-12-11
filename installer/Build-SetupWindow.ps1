$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$work = Join-Path $root 'build/installer'
$payload = Join-Path $work 'ClipTool-Payload.exe'
$output = Join-Path $work 'ClipTool-Setup.exe'
$destination = Join-Path $root 'dist_installer/ClipTool-Setup.exe'
$source = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'ClipTool.iss')
$match = [regex]::Match($source, '(?m)^#define MyAppVersion "(\d+\.\d+(?:\.\d+)?)"')
if (-not $match.Success) { throw 'MyAppVersion missing in ClipTool.iss.' }
$version = $match.Groups[1].Value
$compiler = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
$wpf = Join-Path (Split-Path -Parent $compiler) 'WPF'
$metadata = Join-Path $work 'SetupVersion.cs'
$icon = Join-Path $root 'cliptool.ico'
@"
using System.Reflection;
[assembly: AssemblyTitle("ClipTool Setup")]
[assembly: AssemblyProduct("ClipTool")]
[assembly: AssemblyCompany("ClipTool")]
[assembly: AssemblyFileVersion("$version")]
[assembly: AssemblyInformationalVersion("$version")]
"@ | Set-Content -LiteralPath $metadata -Encoding ascii
$arguments = @(
    '/nologo', '/target:winexe', '/optimize+', "/out:$output",
    "/reference:$(Join-Path $wpf 'WindowsBase.dll')",
    "/reference:$(Join-Path $wpf 'PresentationCore.dll')",
    "/reference:$(Join-Path $wpf 'PresentationFramework.dll')",
    '/reference:System.Xaml.dll',
    "/win32icon:$icon",
    "/win32manifest:$(Join-Path $PSScriptRoot 'SetupWindow.manifest')",
    "/resource:$payload,ClipTool.Payload",
    $metadata, (Join-Path $PSScriptRoot 'SetupWindow.cs')
)
& $compiler @arguments
if ($LASTEXITCODE -ne 0) { throw "Setup window compilation failed ($LASTEXITCODE)." }
if (([Diagnostics.FileVersionInfo]::GetVersionInfo($output).ProductVersion).Trim() -ne $version) {
    throw 'The packaged Setup version does not match ClipTool.iss.'
}
Move-Item -LiteralPath $output -Destination $destination -Force
