[CmdletBinding()]
param([string] $Version, [switch] $BuildOnly, [switch] $Resume, [switch] $ReplaceDraftAsset,
      [switch] $WindowsUpload)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$repo = 'zarekdurka/ClipTool'
$assetName = 'ClipTool-Setup.exe'
$env:GH_PROMPT_DISABLED = '1'
$utf8 = [Text.UTF8Encoding]::new($false)
$interactive = $PSBoundParameters.Count -eq 0

function Invoke-Gh {
    $result = & gh @args
    if ($LASTEXITCODE -ne 0) { throw "GitHub CLI завершился с кодом $LASTEXITCODE." }
    $result
}

function Clear-ReleaseDrafts {
    $drafts = @(Invoke-Gh api --paginate "repos/$repo/releases?per_page=100" --jq '.[] | select(.draft) | {id,tag_name,name}' |
        ForEach-Object { $_ | ConvertFrom-Json })
    if (-not $drafts.Count) {
        Write-Host 'Черновиков нет.'
        return
    }
    Write-Host "Черновики в $repo, которые будут удалены вместе с вложениями:"
    foreach ($item in $drafts) { Write-Host ("  {0} — {1}" -f $item.tag_name, $item.name) }
    if ((Read-Host 'Введи УДАЛИТЬ для подтверждения или нажми Enter, чтобы оставить черновики').Trim() -ne 'УДАЛИТЬ') {
        Write-Host 'Черновики оставлены.'
        return
    }
    foreach ($item in $drafts) {
        $latest = Invoke-Gh api "repos/$repo/releases/$($item.id)" | ConvertFrom-Json
        if ($latest.draft) {
            Invoke-Gh api --method DELETE "repos/$repo/releases/$($item.id)" | Out-Null
            Write-Host "Удалён черновик $($item.tag_name)."
        }
    }
}

if ($interactive) {
    Write-Host '1. Выпустить релиз или продолжить загрузку'
    Write-Host '2. Удалить все черновики на GitHub'
    $choice = Read-Host 'Выбери 1 или 2. Enter — выпуск'
    if ($choice -eq '2') {
        Clear-ReleaseDrafts
        return
    }
    if ($choice -and $choice -ne '1') { throw 'Выбери 1 или 2.' }
    $WindowsUpload = $true
}

$versionFiles = [ordered]@{
    'updater.py' = '(?m)^APP_VERSION = "(?<version>\d+(?:\.\d+){1,2})"(?=\r?$)'
    'installer/ClipTool.iss' = '(?m)^#define MyAppVersion "(?<version>\d+(?:\.\d+){1,2})"(?=\r?$)'
}
$original = @{}
foreach ($relative in $versionFiles.Keys) {
    $original[$relative] = [IO.File]::ReadAllBytes((Join-Path $PSScriptRoot $relative))
    $source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot $relative))
    if ([regex]::Matches($source, $versionFiles[$relative]).Count -ne 1) {
        throw "Не удалось однозначно найти версию в $relative."
    }
    if ($relative -eq 'updater.py') {
        $current = [regex]::Match($source, $versionFiles[$relative]).Groups['version'].Value
    }
}
if (-not $Version) {
    $Version = Read-Host "Версия релиза. Enter — $current"
    if (-not $Version.Trim()) { $Version = $current }
}
$Version = ($Version.Trim() -replace '^v', '')
if ($Version -notmatch '^(0|[1-9]\d*)\.(0|[1-9]\d*)(?:\.(0|[1-9]\d*))?$') {
    throw 'Укажи версию в формате 2.0 или 2.0.1.'
}
$tag = "v$Version"
$title = "ClipTool $Version"
$work = Join-Path $PSScriptRoot "build/release/$tag"
$installer = Join-Path $work $assetName
$notesFile = Join-Path $work 'notes.md'

if ($interactive -and (Test-Path -LiteralPath $installer -PathType Leaf)) {
    $savedVersion = ([Diagnostics.FileVersionInfo]::GetVersionInfo($installer).ProductVersion).Trim()
    if ($savedVersion -eq $Version) {
        $choice = Read-Host "Установщик $Version уже собран. Enter — продолжить, 2 — собрать заново"
        if (-not $choice) { $Resume = $true }
        elseif ($choice -ne '2') { throw 'Нажми Enter для продолжения или введи 2.' }
    }
}

function Get-GitHubAsset($ReleaseId, $Name = $assetName) {
    $assets = Invoke-Gh api "repos/$repo/releases/$ReleaseId/assets" | ConvertFrom-Json
    $assets | Where-Object name -eq $Name | Select-Object -First 1
}

function Remove-GitHubAsset($Asset) {
    # Interrupted uploads can leave a starter asset visible only through the REST API.
    Invoke-Gh api --method DELETE "repos/$repo/releases/assets/$($Asset.id)" | Out-Null
}

function Test-GitHubAsset($Asset, $LocalFile, $Digest) {
    return ($Asset -and $Asset.state -eq 'uploaded' -and
        $Asset.size -eq (Get-Item -LiteralPath $LocalFile).Length -and $Asset.digest -eq $Digest)
}

function Send-InstallerWithWindows($Uri, $LocalFile, $Token) {
    $file = [IO.File]::OpenRead($LocalFile)
    $request = [Net.HttpWebRequest]::Create($Uri)
    $request.Method = 'POST'
    $request.ContentType = 'application/octet-stream'
    $request.ContentLength = $file.Length
    $request.Headers['Authorization'] = "Bearer $Token"
    $request.AllowAutoRedirect = $false
    $request.AllowWriteStreamBuffering = $false
    $request.Timeout = 1800000
    $request.ReadWriteTimeout = 120000
    $request.ServicePoint.Expect100Continue = $false
    $clock = [Diagnostics.Stopwatch]::StartNew()
    try {
        $stream = $request.GetRequestStream()
        try {
            $buffer = New-Object byte[] 262144
            $sent = 0L
            $lastUpdate = -1.0
            while (($count = $file.Read($buffer, 0, $buffer.Length)) -gt 0) {
                $stream.Write($buffer, 0, $count)
                $sent += $count
                $seconds = $clock.Elapsed.TotalSeconds
                if ($seconds - $lastUpdate -ge 1 -or $sent -eq $file.Length) {
                    $lastUpdate = $seconds
                    $rate = $sent * 8 / [Math]::Max($seconds, 0.1) / 1e6
                    $status = '{0:N1} / {1:N1} МБ, {2:N2} Мбит/с' -f ($sent / 1e6), ($file.Length / 1e6), $rate
                    Write-Progress -Activity 'Отправка установщика в GitHub' -Status $status -PercentComplete ([int](100 * $sent / $file.Length))
                }
            }
        } finally {
            $stream.Dispose()
        }
        Write-Progress -Activity 'Отправка установщика в GitHub' -Status 'Ожидаю ответ GitHub' -PercentComplete 100
        $reply = $request.GetResponse()
        try {
            if ([int]$reply.StatusCode -ne 201) { throw "GitHub ответил HTTP $([int]$reply.StatusCode)." }
        } finally {
            $reply.Dispose()
        }
    } finally {
        $request.Abort()
        $file.Dispose()
        Write-Progress -Activity 'Отправка установщика в GitHub' -Completed
    }
}

if (-not $BuildOnly) {
    foreach ($tool in ('gh', 'curl.exe')) { Get-Command $tool -ErrorAction Stop | Out-Null }
    Invoke-Gh auth token --hostname github.com | Out-Null
    $permission = Invoke-Gh repo view $repo --json viewerPermission --jq .viewerPermission
    if ($permission -notin ('WRITE', 'MAINTAIN', 'ADMIN')) {
        throw "У аккаунта нет права выпускать релиз в $repo."
    }
    $releases = Invoke-Gh release list --repo $repo --limit 100 --json 'tagName,isDraft,isPrerelease' | ConvertFrom-Json
    $existing = $releases | Where-Object tagName -eq $tag | Select-Object -First 1
    if ($existing -and -not $existing.isDraft) {
        throw "Релиз $tag уже опубликован. Укажи новую версию."
    }
    $newer = $releases | Where-Object {
        -not $_.isDraft -and -not $_.isPrerelease -and
        $_.tagName -match '^v\d+(?:\.\d+){1,2}$' -and
        [version]$_.tagName.Substring(1) -ge [version]$Version
    } | Select-Object -First 1
    if ($newer) { throw "Новая версия должна быть выше опубликованной $($newer.tagName)." }
    New-Item -ItemType Directory -Force -Path $work | Out-Null
    $notes = ''
    if (-not ($Resume -and (Test-Path -LiteralPath $notesFile))) {
        Write-Host 'Скопируй текст релиза (Ctrl+C), вернись сюда и нажми Enter. Для прежнего описания введи - и нажми Enter.'
        if ((Read-Host) -ne '-') {
            $notes = [string](Get-Clipboard -Raw)
        }
    }
    if (-not $notes.Trim() -and (Test-Path -LiteralPath $notesFile)) {
        $notes = [IO.File]::ReadAllText($notesFile)
    } elseif (-not $notes.Trim() -and $existing) {
        $notes = (Invoke-Gh release view $tag --repo $repo --json body | ConvertFrom-Json).body
    }
    [IO.File]::WriteAllText($notesFile, [string]$notes, $utf8)
}

$builtInstaller = Join-Path $PSScriptRoot "dist_installer/$assetName"
if ($Resume -and -not (Test-Path -LiteralPath $installer)) {
    throw "Собранного файла для продолжения нет: $installer"
}
if (-not $Resume) {
    Write-Host "Обновляю версию до $Version и собираю установщик."
    try {
        foreach ($relative in $versionFiles.Keys) {
            $path = Join-Path $PSScriptRoot $relative
            $source = [IO.File]::ReadAllText($path)
            $pattern = [regex]$versionFiles[$relative]
            $updated = $pattern.Replace($source, {
                param($match)
                $match.Value.Replace('"' + $match.Groups['version'].Value + '"', '"' + $Version + '"')
            }, 1)
            if ($updated -cne $source) {
                $bytes = $original[$relative]
                $bom = $bytes.Length -ge 3 -and $bytes[0] -eq 239 -and $bytes[1] -eq 187 -and $bytes[2] -eq 191
                [IO.File]::WriteAllText($path, $updated, [Text.UTF8Encoding]::new($bom))
            }
        }
        & (Join-Path $PSScriptRoot 'build.bat') --release
        if ($LASTEXITCODE -ne 0) { throw "Сборка завершилась с кодом $LASTEXITCODE." }
        if (([Diagnostics.FileVersionInfo]::GetVersionInfo($builtInstaller).ProductVersion).Trim() -ne $Version) {
            throw 'Версия в собранном установщике не совпадает с версией релиза.'
        }
    } catch {
        foreach ($relative in $versionFiles.Keys) {
            [IO.File]::WriteAllBytes((Join-Path $PSScriptRoot $relative), $original[$relative])
        }
        throw
    }
    if ($BuildOnly) {
        Write-Host "Готово: $builtInstaller"
        return
    }
    Copy-Item -LiteralPath $builtInstaller -Destination $installer -Force
}
if (([Diagnostics.FileVersionInfo]::GetVersionInfo($installer).ProductVersion).Trim() -ne $Version) {
    throw "Версия сохранённого установщика не совпадает с $Version."
}
if ($BuildOnly) { return }

if (-not $existing) {
    Invoke-Gh release create $tag --repo $repo --draft --title $title --notes-file $notesFile | Out-Host
}
$draft = Invoke-Gh release view $tag --repo $repo --json 'databaseId,isDraft' | ConvertFrom-Json
if (-not $draft.isDraft) { throw "Релиз $tag уже опубликован." }
$uploadAsset = Get-GitHubAsset $draft.databaseId
$digest = 'sha256:' + (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
if (-not (Test-GitHubAsset $uploadAsset $installer $digest)) {
    if ($uploadAsset -and -not $ReplaceDraftAsset) {
        $answer = Read-Host "В черновике $tag есть другой установщик. Заменить после проверки нового? Введи ДА"
        if ($answer -ne 'ДА') { throw 'Замена отменена. Новый установщик сохранён локально.' }
    }
    # Keep the existing setup until GitHub verifies the replacement. Resume can
    # also promote a verified staging asset if the previous promotion stopped halfway.
    $stagingName = 'ClipTool-Setup.pending.exe'
    $staged = Get-GitHubAsset $draft.databaseId $stagingName
    if (-not (Test-GitHubAsset $staged $installer $digest)) {
        if ($staged) {
            Remove-GitHubAsset $staged
        }
        $size = (Get-Item -LiteralPath $installer).Length
        Write-Host ("Загружаю {0:N1} МБ. Avg Upload и Current Speed показывают скорость в байтах/с." -f ($size / 1e6))
        $url = "https://uploads.github.com/repos/$repo/releases/$($draft.databaseId)/assets?name=$stagingName"
        $response = Join-Path $work 'upload.json'
        $token = Invoke-Gh auth token --hostname github.com
        $curlArgs = @(
            '-q', '--http1.1', '--header', '@-', '--header', 'Content-Type: application/octet-stream',
            '--header', 'Expect:', '--data-binary', ("@$installer"), '--fail-with-body',
            '--connect-timeout', '15', '--speed-limit', '1024', '--speed-time', '45', '--max-time', '1800',
            '--output', $response, '--write-out', '\nHTTP %{http_code}. Upload %{speed_upload} B/s, %{time_total} s.\n', $url
        )
        try {
            if ($WindowsUpload) {
                Write-Host 'Загружаю через Windows PowerShell.'
                Send-InstallerWithWindows $url $installer $token
                $curlExit = 0
            } else {
                "Authorization: Bearer $token" | & curl.exe @curlArgs
                $curlExit = $LASTEXITCODE
            }
        } finally {
            Remove-Variable token -ErrorAction SilentlyContinue
        }
        $staged = Get-GitHubAsset $draft.databaseId $stagingName
        if ($curlExit -ne 0 -and -not (Test-GitHubAsset $staged $installer $digest)) {
            Write-Host 'Повторяю отправку через GitHub CLI. В этом режиме индикатор скорости недоступен.'
            $stagingFile = Join-Path $work $stagingName
            Copy-Item -LiteralPath $installer -Destination $stagingFile -Force
            try {
                $uploadArgs = @('release', 'upload', $tag, $stagingFile, '--repo', $repo)
                if ($staged) { Remove-GitHubAsset $staged }
                Invoke-Gh @uploadArgs | Out-Host
            } catch {
                throw "Загрузка не завершилась. Для повтора запусти release.bat -Version $Version -Resume. $($_.Exception.Message)"
            } finally {
                Remove-Item -LiteralPath $stagingFile -ErrorAction SilentlyContinue
            }
            $staged = Get-GitHubAsset $draft.databaseId $stagingName
        }
    }
    if (-not (Test-GitHubAsset $staged $installer $digest)) {
        throw 'GitHub не подтвердил совпадение размера и SHA-256 нового файла. Релиз оставлен черновиком.'
    }
    if ($uploadAsset) {
        Remove-GitHubAsset $uploadAsset
    }
    Invoke-Gh api --method PATCH "repos/$repo/releases/assets/$($staged.id)" -f "name=$assetName" | Out-Null
    $uploadAsset = Get-GitHubAsset $draft.databaseId
}
if (-not (Test-GitHubAsset $uploadAsset $installer $digest)) {
    throw 'GitHub не подтвердил готовность итогового файла. Релиз оставлен черновиком.'
}
Write-Host 'Установщик проверен. Публикую релиз.'
Invoke-Gh release edit $tag --repo $repo --title $title --notes-file $notesFile --draft=false --latest | Out-Host
if ($interactive) { Clear-ReleaseDrafts }
