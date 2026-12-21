# Installeur de DevSecOps Dojo pour Windows 10 et 11, sans droits administrateur (AD-15, AD-20).
#
# Commande unique (voir le README) :
#   [Net.ServicePointManager]::SecurityProtocol = 'Tls12'; $w = New-Object Net.WebClient; if ($env:HTTPS_PROXY) { $w.Proxy = New-Object Net.WebProxy($env:HTTPS_PROXY, $true); $w.Proxy.UseDefaultCredentials = $true }; iex ([Text.Encoding]::UTF8.GetString($w.DownloadData('https://raw.githubusercontent.com/Aliquanto3/devsecops-dojo/main/install.ps1')).TrimStart([char]0xFEFF))
#
# Compatible Windows PowerShell 5.1. Aucune élévation : tout est écrit dans le profil de
# l'utilisateur. Relancé, il met l'application à jour et conserve progress.json.
#
# Réglages (variables d'environnement, toutes facultatives) :
#   DEVSECOPS_DOJO_DATA_DIR        dossier des données (par défaut %LOCALAPPDATA%\DevSecOpsDojo, comme l'application)
#   DEVSECOPS_DOJO_INSTALL_METHOD  clone (défaut) ou zip
#   DEVSECOPS_DOJO_INSTALL_REF     branche ou étiquette à installer (défaut main)
#   HTTPS_PROXY         proxy d'entreprise ; pose aussi UV_SYSTEM_CERTS=true
# Réglages de test (aucun accès réseau, aucune installation réelle) :
#   DEVSECOPS_DOJO_INSTALL_SIMULATE=1, DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT=<version|none>, DEVSECOPS_DOJO_INSTALL_SIMULATE_UV=<version|none>,
#   DEVSECOPS_DOJO_INSTALL_SIMULATE_FAIL=<étapes séparées par des virgules : download, portablegit, clone, sync, preload, checksum,
#     trivy-download, trivy-checksum>,
#   DEVSECOPS_DOJO_INSTALL_LIBONLY=1 (définit les fonctions sans rien lancer).

$script:SavedErrorActionPreference = $ErrorActionPreference
$ErrorActionPreference = 'Stop'
$script:InstallerVersion = 1
$script:RepoUrl = 'https://github.com/Aliquanto3/devsecops-dojo.git'
$script:ZipUrlBase = 'https://github.com/Aliquanto3/devsecops-dojo/archive'
$script:RawUrlBase = 'https://raw.githubusercontent.com/Aliquanto3/devsecops-dojo'
$script:Simulate = ($env:DEVSECOPS_DOJO_INSTALL_SIMULATE -eq '1')
$script:CurrentStep = ''
$script:Proxy = $null
$script:SimLog = $null

# --- Messages -----------------------------------------------------------------------------

function Write-Step([string]$Text) {
    $script:CurrentStep = $Text
    Write-Host ''
    Write-Host "==> $Text" -ForegroundColor Cyan
}

function Write-Info([string]$Text) { Write-Host "    $Text" }

# Avertissement non bloquant : affiché tout de suite, puis rappelé à la fin de l'installation.
$script:Warnings = @()
function Write-Warn([string]$Text) {
    $script:Warnings += $Text
    Write-Host "    Avertissement : $Text" -ForegroundColor Yellow
}

class InstallError : System.Exception {
    [string]$Cause
    [string[]]$Settings
    [string]$Route
    InstallError([string]$cause, [string[]]$settings, [string]$route) : base($cause) {
        $this.Cause = $cause
        $this.Settings = $settings
        $this.Route = $route
    }
}

function New-InstallError([string]$Cause, [string[]]$Settings, [string]$Route) {
    return New-Object InstallError -ArgumentList $Cause, $Settings, $Route
}

function Format-InstallError($Err, [string]$Step) {
    $lines = @("L'installation s'est arrêtée à l'étape « $Step ».", "Cause : $($Err.Cause)")
    if ($Err.Settings -and $Err.Settings.Count -gt 0) {
        $lines += 'Variables à régler : ' + ($Err.Settings -join ' ; ')
    }
    if ($Err.Route) { $lines += "Voie de repli : $($Err.Route)" }
    $lines += 'Relancez la même commande : l''installeur reprend là où il s''est arrêté et ne casse rien.'
    return ($lines -join [Environment]::NewLine)
}

$script:NetworkSettings = @(
    'HTTPS_PROXY (par exemple http://proxy.entreprise:8080)',
    'NO_PROXY=127.0.0.1,localhost',
    'UV_SYSTEM_CERTS=true (certificats de l''entreprise)'
)
$script:RouteText = ('par clone (DEVSECOPS_DOJO_INSTALL_METHOD=clone, il faut git) ou par zip ' +
    '($env:DEVSECOPS_DOJO_INSTALL_METHOD = ''zip''), sans git. ' +
    'À défaut, téléchargez le zip de l''application depuis GitHub, dézippez-le dans le dossier « app » du dossier de données, puis lancez « uv sync » dedans.')

# --- Fonctions pures (testées) ------------------------------------------------------------

# Compatibilité (ancien nom du projet) : les variables WDS_* restent lues quand la variable
# DEVSECOPS_DOJO_* correspondante est absente, avec un avertissement.
foreach ($n in 'DATA_DIR', 'INSTALL_METHOD', 'INSTALL_REF') {
    $oldValue = [Environment]::GetEnvironmentVariable("WDS_$n")
    if ($oldValue -and -not [Environment]::GetEnvironmentVariable("DEVSECOPS_DOJO_$n")) {
        [Console]::Error.WriteLine("Avertissement : la variable WDS_$n est dépréciée, utilisez DEVSECOPS_DOJO_$n.")
        [Environment]::SetEnvironmentVariable("DEVSECOPS_DOJO_$n", $oldValue)
    }
}

function Get-DataDir {
    if ($env:DEVSECOPS_DOJO_DATA_DIR -and $env:DEVSECOPS_DOJO_DATA_DIR.Trim()) { return $env:DEVSECOPS_DOJO_DATA_DIR.Trim() }
    $local = $env:LOCALAPPDATA
    if (-not $local) { $local = Join-Path $env:USERPROFILE 'AppData\Local' }
    return (Join-Path $local 'DevSecOpsDojo')
}

# Copie l'ancien dossier de données (« WaveDevSecOps ») vers le nouveau s'il n'existe pas encore,
# sans le sous-dossier app\ (réinstallé), ni le verrou app.lock, ni les environnements Python. Jamais bloquant, l'ancien dossier n'est pas modifié.
function Copy-LegacyDataDir([string]$DataDir) {
    if ($env:DEVSECOPS_DOJO_DATA_DIR -and $env:DEVSECOPS_DOJO_DATA_DIR.Trim()) { return }
    $old = Join-Path (Split-Path -Parent $DataDir) 'WaveDevSecOps'
    if (-not (Test-Path -LiteralPath $old -PathType Container) -or (Test-Path -LiteralPath $DataDir)) { return }
    $stage = "$DataDir.migration-$PID"
    try {
        New-Item -ItemType Directory -Path $stage -Force | Out-Null
        Get-ChildItem -LiteralPath $old -Force | Where-Object { $_.Name -notin 'app', 'app.lock' } |
            Copy-Item -Destination $stage -Recurse -Force -ErrorAction Stop
        # Environnements Python copiés (dossiers à pyvenv.cfg) : chemins absolus vers l'ancien
        # dossier ; l'application les recrée hors ligne au premier usage.
        $venvs = @(Get-ChildItem -LiteralPath $stage -Recurse -Force -File -Filter 'pyvenv.cfg')
        foreach ($cfg in $venvs) {
            if (Test-Path -LiteralPath $cfg.DirectoryName) {
                Remove-Item -LiteralPath $cfg.DirectoryName -Recurse -Force -ErrorAction Stop
            }
        }
        Move-Item -LiteralPath $stage -Destination $DataDir -ErrorAction Stop
        Write-Info "Données de l'ancienne version copiées depuis $old."
    } catch {
        Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
        [Console]::Error.WriteLine("Avertissement : les données de l'ancienne version ($old) n'ont pas pu être copiées ; l'ancien dossier n'est pas modifié.")
    }
}

function ConvertTo-VersionParts([string]$Text) {
    # Les composantes numériques de tête : « 2.43.0.windows.1 » donne 2, 43, 0.
    $m = [regex]::Match($Text, '^\s*v?(\d+(?:\.\d+)*)')
    if (-not $m.Success) { return @() }
    return @($m.Groups[1].Value.Split('.') | ForEach-Object { [int]$_ })
}

function Test-VersionAtLeast([string]$Version, [string]$Minimum) {
    $a = @(ConvertTo-VersionParts $Version)
    $b = @(ConvertTo-VersionParts $Minimum)
    if ($a.Count -eq 0) { return $false }
    $n = [Math]::Max($a.Count, $b.Count)
    for ($i = 0; $i -lt $n; $i++) {
        $x = if ($i -lt $a.Count) { $a[$i] } else { 0 }
        $y = if ($i -lt $b.Count) { $b[$i] } else { 0 }
        if ($x -ne $y) { return ($x -gt $y) }
    }
    return $true
}

function Read-ToolsRegistry([string]$Path) {
    # Lecteur minimal de tools.toml (pas de parseur TOML en PowerShell 5.1) : `[[tool]]`,
    # ses sous-tables `[tool.<nom>]`, valeurs textes entre guillemets et listes de textes.
    $tools = [ordered]@{}
    $current = $null
    $sub = $null
    foreach ($raw in [IO.File]::ReadAllLines($Path, [Text.Encoding]::UTF8)) {
        $line = $raw.Trim()
        if (-not $line -or $line.StartsWith('#')) { continue }
        if ($line -eq '[[tool]]') { $current = @{}; $sub = $null; continue }
        # Noms à chiffres admis : `[tool.sha256]`, `linux_arm64` (sommes par plateforme).
        $header = [regex]::Match($line, '^\[tool\.([A-Za-z0-9_]+)\]$')
        if ($header.Success) { $sub = $header.Groups[1].Value; continue }
        if ($null -eq $current) { continue }
        $kv = [regex]::Match($line, '^([A-Za-z0-9_]+)\s*=\s*(.*)$')
        if (-not $kv.Success) { continue }
        $key = $kv.Groups[1].Value
        $rest = $kv.Groups[2].Value.Trim()
        $value = $null
        $str = [regex]::Match($rest, '^"([^"]*)"')
        $lit = [regex]::Match($rest, "^'([^']*)'")
        if ($str.Success) { $value = $str.Groups[1].Value }
        elseif ($lit.Success) { $value = $lit.Groups[1].Value }
        elseif ($rest.StartsWith('[')) {
            $value = @([regex]::Matches($rest, '"([^"]*)"') | ForEach-Object { $_.Groups[1].Value })
        }
        else { continue }
        $name = if ($sub) { "${sub}_$key" } else { $key }
        $current[$name] = $value
        if ($key -eq 'id' -and -not $sub) { $tools[$value] = $current }
    }
    return $tools
}

function Get-ProvisionedVersion($Tool) {
    # Table `windows` si la version diffère selon le système, sinon la valeur unique.
    if ($Tool.ContainsKey('provisioned_version_windows')) { return $Tool['provisioned_version_windows'] }
    return $Tool['provisioned_version']
}

function Get-PortableGitUrl([string]$Version) {
    # 2.56.0.windows.2 : étiquette v2.56.0.windows.2, fichier PortableGit-2.56.0.2-64-bit.7z.exe.
    # 2.56.0.windows.1 : fichier PortableGit-2.56.0-64-bit.7z.exe.
    $m = [regex]::Match($Version, '^(\d+(?:\.\d+)*)\.windows\.(\d+)$')
    if (-not $m.Success) {
        throw (New-InstallError "Version de git illisible dans tools.toml : « $Version »." @() 'corrigez le registre tools.toml, ou installez git vous-même (version 2.38 ou plus).')
    }
    $file = if ([int]$m.Groups[2].Value -gt 1) { "$($m.Groups[1].Value).$($m.Groups[2].Value)" } else { $m.Groups[1].Value }
    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'arm64' } else { '64-bit' }
    return "https://github.com/git-for-windows/git/releases/download/v$Version/PortableGit-$file-$arch.7z.exe"
}

function New-InstallRecord($Previous, [hashtable]$Versions, [string]$Method, [string]$AppDir, [double]$DurationSeconds, [datetimeoffset]$Now) {
    # `installed_at` : date de la première installation (lue par progress.json) ; `updated_at` : dernière passe.
    $first = $Now.ToString('o')
    $count = 1
    if ($Previous -and $Previous.installed_at) { $first = [string]$Previous.installed_at }
    if ($Previous -and $Previous.run_count) { $count = [int]$Previous.run_count + 1 }
    return [ordered]@{
        schema_version = 1
        installed_at   = $first
        updated_at     = $Now.ToString('o')
        run_count      = $count
        duration_s     = [Math]::Round($DurationSeconds, 1)
        method         = $Method
        app_dir        = $AppDir
        versions       = $Versions
    }
}

function Write-JsonFile([string]$Path, $Object) {
    $json = $Object | ConvertTo-Json -Depth 6
    $dir = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    $tmp = "$Path.tmp"
    [IO.File]::WriteAllText($tmp, $json, (New-Object Text.UTF8Encoding($false)))
    Move-Item -LiteralPath $tmp -Destination $Path -Force
}

function Read-PreviousInstall([string]$DataDir) {
    $path = Join-Path $DataDir 'install.json'
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    try { $data = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json }
    catch { return $null }   # illisible : on le réécrit
    if ($data.schema_version -and [int]$data.schema_version -gt 1) {
        throw (New-InstallError "install.json vient d'une version plus récente de l'application (schema_version $($data.schema_version))." @() 'mettez à jour l''installeur avec la commande du README à jour ; rien n''a été modifié.')
    }
    return $data
}

# --- Réseau, simulation -------------------------------------------------------------------

function Test-SimulatedFailure([string]$Step) {
    if (-not $script:Simulate -or -not $env:DEVSECOPS_DOJO_INSTALL_SIMULATE_FAIL) { return $false }
    return (@($env:DEVSECOPS_DOJO_INSTALL_SIMULATE_FAIL.Split(',') | ForEach-Object { $_.Trim() }) -contains $Step)
}

function Add-SimLog([string]$Text) {
    if ($script:SimLog) { Add-Content -LiteralPath $script:SimLog -Value $Text -Encoding UTF8 }
}

function Initialize-Network {
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }
    $script:Proxy = $null
    $proxy = $env:HTTPS_PROXY
    if (-not $proxy) { $proxy = $env:https_proxy }
    if ($proxy -and $proxy.Trim()) {
        $script:Proxy = $proxy.Trim()
        $env:UV_SYSTEM_CERTS = 'true'
        Write-Info "Proxy détecté : les téléchargements passent par lui, UV_SYSTEM_CERTS=true."
    }
}

function Save-File([string]$Url, [string]$Destination) {
    # Téléchargement vers un fichier .part, renommé à la fin : un échec ne laisse jamais un fichier tronqué.
    if (Test-Path -LiteralPath $Destination) {
        if ((Get-Item -LiteralPath $Destination).Length -gt 0) { Write-Info "Déjà téléchargé : $(Split-Path -Leaf $Destination)"; return }
    }
    $dir = Split-Path -Parent $Destination
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    if ($script:Simulate) {
        Add-SimLog "download $Url"
        if (Test-SimulatedFailure 'download') {
            throw (New-InstallError "Le téléchargement de $Url a échoué (simulation)." $script:NetworkSettings $script:RouteText)
        }
        if ($Url.EndsWith('/tools.toml') -and $env:DEVSECOPS_DOJO_INSTALL_SIMULATE_TOOLS_TOML) {
            Copy-Item -LiteralPath $env:DEVSECOPS_DOJO_INSTALL_SIMULATE_TOOLS_TOML -Destination $Destination -Force
        }
        else { [IO.File]::WriteAllText($Destination, 'simulation') }
        return
    }
    $part = "$Destination.part"
    # Locale à la fonction : sous PowerShell 5.1, la barre de progression ralentit fortement Invoke-WebRequest.
    $ProgressPreference = 'SilentlyContinue'
    try {
        $request = @{ Uri = $Url; OutFile = $part; UseBasicParsing = $true }
        if ($script:Proxy) { $request["Proxy"] = $script:Proxy; $request["ProxyUseDefaultCredentials"] = $true }
        Invoke-WebRequest @request
        Move-Item -LiteralPath $part -Destination $Destination -Force
    }
    catch {
        Remove-Item -LiteralPath $part -Force -ErrorAction SilentlyContinue
        throw (New-InstallError "Le téléchargement de $Url a échoué : $($_.Exception.Message)" $script:NetworkSettings $script:RouteText)
    }
}

function ConvertTo-ArgumentString([string[]]$Arguments) {
    return (($Arguments | ForEach-Object { if ($_ -match '[\s"]') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ } }) -join ' ')
}

function Invoke-Native([string]$File, [string[]]$Arguments, [string]$WorkingDirectory) {
    # Lance un programme sans shell et rend son code de sortie (Start-Process évite les
    # erreurs « NativeCommandError » de PowerShell 5.1 quand un programme écrit sur stderr).
    $p = @{ FilePath = $File; ArgumentList = (ConvertTo-ArgumentString $Arguments); Wait = $true; PassThru = $true; NoNewWindow = $true }
    if ($WorkingDirectory) { $p['WorkingDirectory'] = $WorkingDirectory }
    $proc = Start-Process @p
    return $proc.ExitCode
}

function Get-ToolVersionText([string]$Exe, [string[]]$Arguments, [string]$Pattern) {
    try {
        $out = & $Exe @Arguments 2>$null | Out-String
        $m = [regex]::Match($out, $Pattern)
        if ($m.Success) { return $m.Groups[1].Value }
    }
    catch { }
    return $null
}

# --- Étapes -------------------------------------------------------------------------------

function Get-HostGit([string]$DataDir, [hashtable]$Tool) {
    # Rend @{ Path; Version; Source } du git utilisable, ou $null. Un git du poste suffisant
    # est gardé tel quel ; sinon un PortableGit déjà provisionné est réutilisé.
    $min = $Tool['min_version']
    if ($script:Simulate) {
        $v = $env:DEVSECOPS_DOJO_INSTALL_SIMULATE_GIT
        if ($v -and $v -ne 'none' -and (Test-VersionAtLeast $v $min)) { return @{ Path = 'git'; Version = $v; Source = 'host' } }
    }
    else {
        $cmd = Get-Command git -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($cmd) {
            $v = Get-ToolVersionText $cmd.Source @('--version') 'git version (\d+(?:\.\d+)+)'
            if ($v -and (Test-VersionAtLeast $v $min)) { return @{ Path = $cmd.Source; Version = $v; Source = 'host' } }
        }
    }
    $provisioned = Join-Path $DataDir 'tools\git\cmd\git.exe'
    if (Test-Path -LiteralPath $provisioned) {
        $v = if ($script:Simulate) { Get-ProvisionedVersion $Tool } else { Get-ToolVersionText $provisioned @('--version') 'git version (\d+(?:\.\d+)+)' }
        if ($v -and (Test-VersionAtLeast $v $min)) { return @{ Path = $provisioned; Version = $v; Source = 'provisioned' } }
    }
    return $null
}

function Install-PortableGit([string]$DataDir, [hashtable]$Tool) {
    $version = Get-ProvisionedVersion $Tool
    $url = Get-PortableGitUrl $version
    $target = Join-Path $DataDir 'tools\git'
    $archive = Join-Path $DataDir ('cache\downloads\' + (Split-Path -Leaf $url))
    Write-Info "git absent ou antérieur à $($Tool['min_version']) : PortableGit $version (sans droits administrateur)."
    Save-File $url $archive
    if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Recurse -Force }   # extraction partielle d'une passe précédente
    New-Item -ItemType Directory -Path $target -Force | Out-Null
    if ($script:Simulate) {
        Add-SimLog "portablegit -y -gm2 -InstallPath=$target"
        if (Test-SimulatedFailure 'portablegit') {
            throw (New-InstallError 'L''extraction de PortableGit a échoué (simulation).' @('DEVSECOPS_DOJO_DATA_DIR (dossier accessible en écriture, hors antivirus restrictif)') $script:RouteText)
        }
        New-Item -ItemType Directory -Path (Join-Path $target 'cmd') -Force | Out-Null
        [IO.File]::WriteAllText((Join-Path $target 'cmd\git.exe'), 'simulation')
    }
    else {
        $code = Invoke-Native $archive @('-y', '-gm2', "-InstallPath=$target") $null
        if ($code -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $target 'cmd\git.exe'))) {
            Remove-Item -LiteralPath $target -Recurse -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue   # archive peut-être corrompue : retéléchargée
            throw (New-InstallError "L'extraction de PortableGit a échoué (code $code)." @('DEVSECOPS_DOJO_DATA_DIR (dossier accessible en écriture)', 'exclusion de l''antivirus pour ce dossier') $script:RouteText)
        }
    }
    Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue
    return @{ Path = (Join-Path $target 'cmd\git.exe'); Version = $version; Source = 'provisioned' }
}

function Get-HostUv([hashtable]$Tool) {
    $min = $Tool['min_version']
    if ($script:Simulate) {
        $v = $env:DEVSECOPS_DOJO_INSTALL_SIMULATE_UV
        if ($v -and $v -ne 'none' -and (Test-VersionAtLeast $v $min)) { return @{ Path = 'uv'; Version = $v } }
        return $null
    }
    $candidates = @()
    $cmd = Get-Command uv -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) { $candidates += $cmd.Source }
    $candidates += (Join-Path (Get-UvInstallDir) 'uv.exe')
    foreach ($c in $candidates) {
        if (-not (Test-Path -LiteralPath $c)) { continue }
        $v = Get-ToolVersionText $c @('--version') 'uv (\d+(?:\.\d+)+)'
        if ($v -and (Test-VersionAtLeast $v $min)) { return @{ Path = $c; Version = $v } }
    }
    return $null
}

function Get-UvInstallDir {
    if ($env:UV_INSTALL_DIR) { return $env:UV_INSTALL_DIR }
    return (Join-Path $env:USERPROFILE '.local\bin')
}

function ConvertTo-PsLiteral([string]$Text) { return "'" + ($Text -replace "'", "''") + "'" }

function Get-UvInstallerCommand([string]$ScriptPath, [string]$Proxy) {
    # L'installeur d'astral est lu puis passé à iex, comme sa commande officielle : pas de
    # -File, donc pas de blocage par une politique d'exécution imposée par GPO. Le proxy est
    # posé par défaut pour WebClient et Invoke-WebRequest, quel que soit l'outil qu'il utilise.
    $lines = @(
        "`$ErrorActionPreference = 'Stop'",
        "`$ProgressPreference = 'SilentlyContinue'",
        'try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }'
    )
    if ($Proxy) {
        $lines += "`$wdsProxy = New-Object Net.WebProxy($(ConvertTo-PsLiteral $Proxy), `$true)"
        $lines += '$wdsProxy.UseDefaultCredentials = $true'
        $lines += '[Net.WebRequest]::DefaultWebProxy = $wdsProxy'
    }
    $lines += "Invoke-Expression ([IO.File]::ReadAllText($(ConvertTo-PsLiteral $ScriptPath), [Text.Encoding]::UTF8))"
    return ($lines -join [Environment]::NewLine)
}

function Install-Uv([string]$DataDir, [hashtable]$Tool) {
    $version = Get-ProvisionedVersion $Tool
    $url = "https://astral.sh/uv/$version/install.ps1"
    $script = Join-Path $DataDir "cache\downloads\uv-$version-install.ps1"
    Write-Info "uv absent ou antérieur à $($Tool['min_version']) : installation de uv $version dans le profil."
    Save-File $url $script
    if ($script:Simulate) {
        Add-SimLog "uv-install $version"
        return @{ Path = 'uv'; Version = $version }
    }
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes((Get-UvInstallerCommand $script $script:Proxy)))
    $code = Invoke-Native 'powershell.exe' @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $encoded) $null
    $exe = Join-Path (Get-UvInstallDir) 'uv.exe'
    if ($code -ne 0 -or -not (Test-Path -LiteralPath $exe)) {
        Remove-Item -LiteralPath $script -Force -ErrorAction SilentlyContinue
        $cause = "L'installation de uv a échoué (code $code) ; la cause est affichée juste au-dessus par l'installeur d'astral. " +
            'Causes fréquentes : proxy non renseigné, certificats de l''entreprise, antivirus, ou mode de langage restreint de PowerShell (AppLocker).'
        $route = 'installez uv vous-même (https://docs.astral.sh/uv/, version ' + $Tool['min_version'] + ' ou plus, dans le PATH), puis relancez la commande. ' + $script:RouteText
        throw (New-InstallError $cause ($script:NetworkSettings + @('UV_INSTALL_DIR (dossier de uv.exe, par défaut %USERPROFILE%\.local\bin)')) $route)
    }
    return @{ Path = $exe; Version = (Get-ToolVersionText $exe @('--version') 'uv (\d+(?:\.\d+)+)') }
}

function Assert-AppDirReplaceable([string]$AppDir) {
    # Un dossier « app » existant n'est remplacé que s'il est vide ou contient l'application
    # (pyproject.toml ou .git) : un DEVSECOPS_DOJO_DATA_DIR mal placé ne doit pas effacer un dossier de l'utilisateur.
    if (-not (Test-Path -LiteralPath $AppDir)) { return }
    if (Test-Path -LiteralPath (Join-Path $AppDir 'pyproject.toml')) { return }
    if (Test-Path -LiteralPath (Join-Path $AppDir '.git')) { return }
    if (@(Get-ChildItem -LiteralPath $AppDir -Force).Count -eq 0) { return }
    throw (New-InstallError "Le dossier « $AppDir » existe et ne contient pas l'application : il n'est pas modifié." @('DEVSECOPS_DOJO_DATA_DIR (dossier réservé à DevSecOps Dojo)') 'choisissez un autre DEVSECOPS_DOJO_DATA_DIR, ou videz ce dossier « app » vous-même, puis relancez la commande.')
}

function Install-AppByClone([string]$DataDir, [string]$AppDir, [string]$GitExe, [string]$Ref) {
    $sslArgs = @()
    if ($script:Proxy) { $sslArgs = @('-c', 'http.sslBackend=schannel') }   # certificats de l'entreprise, magasin Windows
    Assert-AppDirReplaceable $AppDir
    if ($script:Simulate) {
        if (Test-SimulatedFailure 'clone') {
            throw (New-InstallError 'Le clone de l''application a échoué (simulation).' $script:NetworkSettings $script:RouteText)
        }
        if (Test-Path -LiteralPath (Join-Path $AppDir '.git')) {
            Add-SimLog "update-clone $AppDir"
        }
        else {
            Add-SimLog "clone -c core.autocrlf=false $script:RepoUrl -> $AppDir"
            New-Item -ItemType Directory -Path (Join-Path $AppDir '.git') -Force | Out-Null
        }
        return 'simulation0000000000000000000000000000000000'
    }
    if (Test-Path -LiteralPath (Join-Path $AppDir '.git')) {
        # Mise à jour : récupération puis alignement sur la branche (n'échoue pas sur des fichiers modifiés).
        $c1 = Invoke-Native $GitExe ($sslArgs + @('-c', 'core.autocrlf=false', '-C', $AppDir, 'fetch', '--depth', '1', 'origin', $Ref)) $null
        $c2 = if ($c1 -eq 0) { Invoke-Native $GitExe @('-c', 'core.autocrlf=false', '-C', $AppDir, 'reset', '--hard', 'FETCH_HEAD') $null } else { $c1 }
        if ($c1 -ne 0 -or $c2 -ne 0) {
            throw (New-InstallError "La mise à jour git de l'application a échoué (code $c1/$c2)." $script:NetworkSettings $script:RouteText)
        }
    }
    else {
        $partial = "$AppDir.partial"
        if (Test-Path -LiteralPath $partial) { Remove-Item -LiteralPath $partial -Recurse -Force }   # clone interrompu
        if (Test-Path -LiteralPath $AppDir) { Remove-Item -LiteralPath $AppDir -Recurse -Force }    # reste d'une voie zip
        $code = Invoke-Native $GitExe ($sslArgs + @('-c', 'core.autocrlf=false', 'clone', '--depth', '1', '--branch', $Ref, $script:RepoUrl, $partial)) $null
        if ($code -ne 0) {
            Remove-Item -LiteralPath $partial -Recurse -Force -ErrorAction SilentlyContinue
            throw (New-InstallError "Le clone de $script:RepoUrl a échoué (code $code)." $script:NetworkSettings $script:RouteText)
        }
        Move-Item -LiteralPath $partial -Destination $AppDir
    }
    $rev = Get-ToolVersionText $GitExe @('-C', $AppDir, 'rev-parse', 'HEAD') '([0-9a-f]{40})'
    return $rev
}

function Install-AppByZip([string]$DataDir, [string]$AppDir, [string]$Ref) {
    Assert-AppDirReplaceable $AppDir
    $url = "$script:ZipUrlBase/$Ref.zip"
    $zip = Join-Path $DataDir "cache\downloads\devsecops-dojo-$($Ref -replace '[\\/]', '_').zip"
    Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue   # un zip de branche change : toujours frais
    Save-File $url $zip
    $staging = "$AppDir.new"
    if (Test-Path -LiteralPath $staging) { Remove-Item -LiteralPath $staging -Recurse -Force }
    New-Item -ItemType Directory -Path $staging -Force | Out-Null
    if ($script:Simulate) {
        Add-SimLog "zip-extract $url -> $AppDir"
        [IO.File]::WriteAllText((Join-Path $staging 'pyproject.toml'), 'simulation')
    }
    else {
        $ProgressPreference = 'SilentlyContinue'
        try {
            Expand-Archive -LiteralPath $zip -DestinationPath $staging -Force
            $inner = @(Get-ChildItem -LiteralPath $staging -Directory)
            if ($inner.Count -eq 1 -and -not (Test-Path -LiteralPath (Join-Path $staging 'pyproject.toml'))) {
                # Le zip GitHub contient un seul dossier « devsecops-dojo-<ref> » : on le remonte.
                $tmp = "$staging.inner"
                Move-Item -LiteralPath $inner[0].FullName -Destination $tmp
                Remove-Item -LiteralPath $staging -Recurse -Force
                Move-Item -LiteralPath $tmp -Destination $staging
            }
        }
        catch {
            Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
            throw (New-InstallError "Le zip n'a pas pu être extrait : $($_.Exception.Message)" @('DEVSECOPS_DOJO_DATA_DIR (dossier accessible en écriture)') $script:RouteText)
        }
        if (-not (Test-Path -LiteralPath (Join-Path $staging 'pyproject.toml'))) {
            Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
            throw (New-InstallError 'Le zip ne contient pas l''application attendue (pyproject.toml absent).' @('DEVSECOPS_DOJO_INSTALL_REF') $script:RouteText)
        }
    }
    # Remplacement : l'ancienne version est mise de côté puis supprimée, jamais effacée avant que la nouvelle soit prête.
    $old = "$AppDir.old"
    if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Recurse -Force }
    if (Test-Path -LiteralPath $AppDir) { Move-Item -LiteralPath $AppDir -Destination $old }
    Move-Item -LiteralPath $staging -Destination $AppDir
    if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Recurse -Force -ErrorAction SilentlyContinue }
    return $null
}

function Invoke-UvSync([string]$UvExe, [string]$AppDir) {
    if ($script:Simulate) {
        Add-SimLog "uv sync --frozen in $AppDir"
        if (Test-SimulatedFailure 'sync') {
            throw (New-InstallError '« uv sync » a échoué (simulation).' $script:NetworkSettings $script:RouteText)
        }
        return
    }
    $code = Invoke-Native $UvExe @('sync', '--frozen') $AppDir
    if ($code -ne 0) {
        throw (New-InstallError "« uv sync » a échoué (code $code) : les dépendances Python n'ont pas pu être installées." $script:NetworkSettings $script:RouteText)
    }
}

function Invoke-UvCachePreload([string]$UvExe, [string]$DataDir, [string]$AppDir) {
    # AD-12 : précharge <data>\uv-cache avec l'interpréteur Python géré et chaque paquet de chaque
    # uv.lock du contenu (gabarits d'exercice, états de scénario) : les stations tournent ensuite
    # réseau coupé (`uv sync --offline --frozen`). Seule étape réseau pour les exercices.
    $cache = Join-Path $DataDir 'uv-cache'
    if ($script:Simulate) {
        Add-SimLog "uv-cache-preload $cache"
        if (Test-SimulatedFailure 'preload') {
            throw (New-InstallError 'Le préchargement du cache uv a échoué (simulation).' $script:NetworkSettings $script:RouteText)
        }
        return
    }
    $locks = @(Get-ChildItem -LiteralPath (Join-Path $AppDir 'content') -Recurse -Filter 'uv.lock' -File -ErrorAction SilentlyContinue | Sort-Object FullName)
    if ($locks.Count -eq 0) {
        throw (New-InstallError 'L''application ne contient aucun gabarit d''exercice (uv.lock introuvable dans content).' @() $script:RouteText)
    }
    $venv = Join-Path $DataDir 'cache\preload-venv'
    $vars = [ordered]@{ UV_CACHE_DIR = $cache; UV_PYTHON_INSTALL_DIR = (Join-Path $cache 'python'); UV_PYTHON_PREFERENCE = 'only-managed'; UV_PROJECT_ENVIRONMENT = $venv }
    $saved = @{}
    foreach ($k in $vars.Keys) {
        $saved[$k] = [Environment]::GetEnvironmentVariable($k, 'Process')
        [Environment]::SetEnvironmentVariable($k, $vars[$k], 'Process')
    }
    try {
        foreach ($lock in $locks) {
            $project = $lock.DirectoryName
            Write-Info "Préchargement : $($project.Substring($AppDir.Length).TrimStart('\'))"
            if (Test-Path -LiteralPath $venv) { Remove-Item -LiteralPath $venv -Recurse -Force }
            $code = Invoke-Native $UvExe @('sync', '--frozen', '--all-groups', '--all-extras', '--no-progress', '--project', $project) $project
            if ($code -ne 0) {
                throw (New-InstallError "Le préchargement du cache uv a échoué (code $code) : les paquets des exercices n'ont pas pu être téléchargés ($project)." $script:NetworkSettings $script:RouteText)
            }
        }
    }
    finally {
        foreach ($k in $vars.Keys) { [Environment]::SetEnvironmentVariable($k, $saved[$k], 'Process') }
        if (Test-Path -LiteralPath $venv) { Remove-Item -LiteralPath $venv -Recurse -Force -ErrorAction SilentlyContinue }
    }
}

function Get-Sha256([string]$Path) {
    # .NET plutôt que Get-FileHash : ce module peut manquer quand PSModulePath vient de PowerShell 7.
    $sha = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead($Path)
    try { return (($sha.ComputeHash($stream) | ForEach-Object { $_.ToString('x2') }) -join '') }
    finally { $stream.Dispose(); $sha.Dispose() }
}

function Get-ExpectedChecksum([string]$SumsPath, [string]$Name) {
    # Ligne « <somme>  <nom> » (ou « <somme> *<nom> ») du fichier de sommes de la release.
    foreach ($line in [IO.File]::ReadAllLines($SumsPath)) {
        $parts = @($line.Trim() -split '\s+')
        if ($parts.Count -ge 2 -and ($parts[1] -eq $Name -or $parts[1] -eq "*$Name")) { return $parts[0].ToLowerInvariant() }
    }
    return $null
}

function Install-Gitleaks([string]$DataDir, [hashtable]$Tool) {
    # AD-15 : archive officielle de la release, vérifiée par son fichier de sommes, extraite dans
    # tools\gitleaks. Une somme fausse arrête l'installation de l'outil (rien n'est extrait).
    # Windows ARM64 lance l'archive x64 par émulation.
    $version = Get-ProvisionedVersion $Tool
    $target = Join-Path $DataDir 'tools\gitleaks'
    $exe = Join-Path $target 'gitleaks.exe'
    if (Test-Path -LiteralPath $exe) {
        $found = if ($script:Simulate) { $version } else { Get-ToolVersionText $exe @('version') '(\d+(?:\.\d+)+)' }
        if ($found -eq $version) { Write-Info "gitleaks $version déjà présent."; return $version }
    }
    $name = "gitleaks_${version}_windows_x64.zip"
    $sumsName = "gitleaks_${version}_checksums.txt"
    $base = "https://github.com/gitleaks/gitleaks/releases/download/v$version"
    $downloads = Join-Path $DataDir 'cache\downloads'
    $archive = Join-Path $downloads $name
    $sums = Join-Path $downloads $sumsName
    Write-Info "Installation de gitleaks $version (archive vérifiée par le fichier de sommes de la release)."
    Save-File "$base/$name" $archive
    if (Test-Path -LiteralPath $sums) { Remove-Item -LiteralPath $sums -Force }
    Save-File "$base/$sumsName" $sums
    if ($script:Simulate) {
        $fake = if (Test-SimulatedFailure 'checksum') { '0' * 64 } else { Get-Sha256 $archive }
        [IO.File]::WriteAllText($sums, "$fake  $name`n")
    }
    $expected = Get-ExpectedChecksum $sums $name
    if (-not $expected) {
        Remove-Item -LiteralPath $archive, $sums -Force -ErrorAction SilentlyContinue
        throw (New-InstallError "Vérification de gitleaks : aucune somme de contrôle pour « $name » dans le fichier de sommes de la release." @() $script:RouteText)
    }
    $actual = Get-Sha256 $archive
    if ($actual -ne $expected) {
        Remove-Item -LiteralPath $archive, $sums -Force -ErrorAction SilentlyContinue
        throw (New-InstallError "Vérification de gitleaks : la somme SHA-256 de « $name » ne correspond pas à celle de la release (téléchargement corrompu ou intercepté). L'archive est supprimée, rien n'est installé." $script:NetworkSettings 'relancez la commande ; si cela persiste, un proxy modifie les téléchargements : demandez à votre administrateur réseau.')
    }
    $staging = "$target.new"
    if (Test-Path -LiteralPath $staging) { Remove-Item -LiteralPath $staging -Recurse -Force }
    New-Item -ItemType Directory -Path $staging -Force | Out-Null
    if ($script:Simulate) {
        Add-SimLog "gitleaks-extract $name"
        [IO.File]::WriteAllText((Join-Path $staging 'gitleaks.exe'), 'simulation')
    }
    else {
        try {
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            [IO.Compression.ZipFile]::ExtractToDirectory($archive, $staging)
        }
        catch { }
    }
    if (-not (Test-Path -LiteralPath (Join-Path $staging 'gitleaks.exe'))) {
        Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue
        throw (New-InstallError 'L''archive de gitleaks ne contient pas l''exécutable attendu.' @('DEVSECOPS_DOJO_DATA_DIR (dossier accessible en écriture)') $script:RouteText)
    }
    if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Recurse -Force }
    Move-Item -LiteralPath $staging -Destination $target
    Remove-Item -LiteralPath $archive, $sums -Force -ErrorAction SilentlyContinue
    return $version
}

function Test-Sha256([string]$Path, [string]$Expected) {
    # Vrai si la somme SHA-256 du fichier est celle attendue (64 caractères hexadécimaux).
    if ($Expected -notmatch '^[0-9a-fA-F]{64}$') { return $false }
    return ((Get-Sha256 $Path) -eq $Expected.ToLowerInvariant())
}

function Get-TrivyArchiveName([string]$Version) {
    # Trivy ne publie pas d'archive Windows ARM64 : l'archive x64 y tourne par émulation.
    return "trivy_${Version}_windows-64bit.zip"
}

function Skip-Trivy([string]$Cause) {
    Write-Warn ("Trivy n'est pas installé : $Cause L'installation continue sans lui : le dojo fonctionne sans Trivy, les scénarios qui l''utilisent resteront indisponibles, " +
        'et la page Diagnostic de l''application en dira la raison. Relancez la même commande plus tard pour l''ajouter.')
    return $null
}

function Install-Trivy([string]$DataDir, [hashtable]$Tool) {
    # AD-15 : archive officielle de la release, vérifiée par la somme SHA-256 écrite dans
    # tools.toml (jamais par un fichier de la release), extraite dans tools\trivy. Un échec
    # (téléchargement, somme, extraction) n'arrête pas l'installation : rien n'est installé,
    # l'archive est supprimée, un avertissement le dit (décision du 2026-12-21).
    $version = Get-ProvisionedVersion $Tool
    $target = Join-Path $DataDir 'tools\trivy'
    $exe = Join-Path $target 'trivy.exe'
    if (Test-Path -LiteralPath $exe) {
        $found = if ($script:Simulate) { $version } else { Get-ToolVersionText $exe @('--version') 'Version: (\d+(?:\.\d+)+)' }
        if ($found -eq $version) { Write-Info "Trivy $version déjà présent."; return $version }
    }
    $name = Get-TrivyArchiveName $version
    $expected = [string]$Tool['sha256_windows_x64']
    if ($expected -notmatch '^[0-9a-f]{64}$') {
        return (Skip-Trivy "tools.toml ne donne pas de somme SHA-256 valide pour « $name ».")
    }
    $archive = Join-Path $DataDir "cache\downloads\$name"
    Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue   # toujours vérifié frais
    Write-Info "Installation de Trivy $version (archive vérifiée par la somme SHA-256 de tools.toml)."
    try {
        if (Test-SimulatedFailure 'trivy-download') {
            throw (New-InstallError "Le téléchargement de $name a échoué (simulation)." @() '')
        }
        Save-File "https://github.com/aquasecurity/trivy/releases/download/v$version/$name" $archive
    }
    catch {
        Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue
        $cause = if ($_.Exception -is [InstallError]) { $_.Exception.Cause } else { $_.Exception.Message }
        return (Skip-Trivy "$cause Si un proxy bloque GitHub, réglez HTTPS_PROXY.")
    }
    if ($script:Simulate) {
        # L'archive simulée ne peut pas avoir la vraie somme : on journalise l'attendue et on la reprend.
        Add-SimLog "trivy-verify $name $expected"
        $ok = -not (Test-SimulatedFailure 'trivy-checksum')
    }
    else { $ok = Test-Sha256 $archive $expected }
    if (-not $ok) {
        Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue
        return (Skip-Trivy "la somme SHA-256 de « $name » ne correspond pas à celle de tools.toml (téléchargement corrompu ou intercepté). L'archive est supprimée.")
    }
    $staging = "$target.new"
    if (Test-Path -LiteralPath $staging) { Remove-Item -LiteralPath $staging -Recurse -Force }
    New-Item -ItemType Directory -Path $staging -Force | Out-Null
    if ($script:Simulate) {
        Add-SimLog "trivy-extract $name"
        [IO.File]::WriteAllText((Join-Path $staging 'trivy.exe'), 'simulation')
        [IO.File]::WriteAllText((Join-Path $staging 'LICENSE'), 'simulation')
    }
    else {
        # L'exécutable seul est obligatoire ; LICENSE (Apache-2.0) est gardé à côté s'il est là.
        try {
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            $zip = [IO.Compression.ZipFile]::OpenRead($archive)
            try {
                foreach ($entry in $zip.Entries) {
                    if ($entry.FullName -in @('trivy.exe', 'LICENSE')) {
                        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $staging $entry.FullName), $true)
                    }
                }
            }
            finally { $zip.Dispose() }
        }
        catch { }
    }
    if (-not (Test-Path -LiteralPath (Join-Path $staging 'trivy.exe'))) {
        Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue
        return (Skip-Trivy "l'archive « $name » ne contient pas l'exécutable attendu.")
    }
    if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Recurse -Force }
    Move-Item -LiteralPath $staging -Destination $target
    Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue
    return $version
}

function Get-RegistryPath([string]$DataDir, [string]$Ref) {
    if ($PSScriptRoot) {
        $local = Join-Path $PSScriptRoot 'tools.toml'
        if (Test-Path -LiteralPath $local) { return $local }
    }
    $cached = Join-Path $DataDir 'cache\tools.toml'
    if (Test-Path -LiteralPath $cached) { Remove-Item -LiteralPath $cached -Force }
    Save-File "$script:RawUrlBase/$Ref/tools.toml" $cached
    return $cached
}

# --- Parcours principal -------------------------------------------------------------------

function Invoke-Install {
    $watch = [Diagnostics.Stopwatch]::StartNew()
    $dataDir = Get-DataDir
    Copy-LegacyDataDir $dataDir
    $method = if ($env:DEVSECOPS_DOJO_INSTALL_METHOD) { $env:DEVSECOPS_DOJO_INSTALL_METHOD.Trim().ToLowerInvariant() } else { 'clone' }
    if ($method -notin @('clone', 'zip')) {
        throw (New-InstallError "DEVSECOPS_DOJO_INSTALL_METHOD vaut « $method » : seules les valeurs clone et zip existent." @('DEVSECOPS_DOJO_INSTALL_METHOD=clone ou zip') '')
    }
    $ref = if ($env:DEVSECOPS_DOJO_INSTALL_REF) { $env:DEVSECOPS_DOJO_INSTALL_REF.Trim() } else { 'main' }
    $appDir = Join-Path $dataDir 'app'

    Write-Step 'Préparation'
    foreach ($d in @($dataDir, (Join-Path $dataDir 'tools'), (Join-Path $dataDir 'cache'))) {
        if (-not (Test-Path -LiteralPath $d)) { New-Item -ItemType Directory -Path $d -Force | Out-Null }
    }
    if ($script:Simulate) { $script:SimLog = Join-Path $dataDir 'install.simulation.log' }
    $previous = Read-PreviousInstall $dataDir
    $progress = Join-Path $dataDir 'progress.json'
    if ($previous) { Write-Info 'Installation existante : mise à jour (progress.json est conservé).' }
    Write-Info "Dossier des données : $dataDir"
    Initialize-Network

    Write-Step 'Registre des outils (tools.toml)'
    $registry = Read-ToolsRegistry (Get-RegistryPath $dataDir $ref)
    foreach ($id in @('git', 'uv', 'gitleaks')) {
        if (-not $registry.Contains($id)) {
            throw (New-InstallError "tools.toml ne déclare pas l'outil « $id »." @() 'récupérez une version à jour de l''application (zip depuis GitHub).')
        }
    }

    $versions = [ordered]@{}
    $git = $null
    if ($method -eq 'clone') {
        Write-Step 'git'
        $git = Get-HostGit $dataDir $registry['git']
        if ($git) { Write-Info "git $($git.Version) gardé tel quel ($($git.Source))." }
        else { $git = Install-PortableGit $dataDir $registry['git'] }
        $versions['git'] = $git.Version
        $versions['git_source'] = $git.Source
    }
    else {
        # La voie zip n'a pas besoin de git pour l'installation ; git sera provisionné au besoin au prochain lancement par clone.
        $git = Get-HostGit $dataDir $registry['git']
        if ($git) { $versions['git'] = $git.Version; $versions['git_source'] = $git.Source }
        else {
            Write-Info "Attention : git $($registry['git']['min_version']) ou plus est introuvable. La voie zip s'en passe pour l'installation, mais les exercices en ont besoin : relancez sans DEVSECOPS_DOJO_INSTALL_METHOD=zip pour que l'installeur le provisionne, ou installez git vous-même."
            Add-SimLog 'zip: git absent, non provisionné'
        }
    }

    Write-Step 'uv'
    $uv = Get-HostUv $registry['uv']
    if ($uv) { Write-Info "uv $($uv.Version) gardé tel quel." }
    else { $uv = Install-Uv $dataDir $registry['uv'] }
    $versions['uv'] = $uv.Version

    Write-Step "Application ($method)"
    if ($method -eq 'clone') {
        $rev = Install-AppByClone $dataDir $appDir $git.Path $ref
        $versions['app'] = "git:$ref@$rev"
    }
    else {
        Install-AppByZip $dataDir $appDir $ref | Out-Null
        $versions['app'] = "zip:$ref"
    }

    Write-Step 'Dépendances Python (uv sync)'
    Invoke-UvSync $uv.Path $appDir

    Write-Step 'Cache uv hors ligne (uv-cache)'
    Invoke-UvCachePreload $uv.Path $dataDir $appDir

    Write-Step 'gitleaks'
    $versions['gitleaks'] = Install-Gitleaks $dataDir $registry['gitleaks']

    Write-Step 'Trivy'
    $trivy = if ($registry.Contains('trivy')) { Install-Trivy $dataDir $registry['trivy'] } else { Skip-Trivy 'tools.toml ne le déclare pas.' }
    if ($trivy) { $versions['trivy'] = $trivy }

    Write-Step 'Enregistrement'
    $watch.Stop()
    $record = New-InstallRecord $previous $versions $method $appDir $watch.Elapsed.TotalSeconds ([datetimeoffset]::Now)
    Write-JsonFile (Join-Path $dataDir 'install.json') $record
    Write-Info "install.json écrit dans $dataDir ($([Math]::Round($watch.Elapsed.TotalSeconds)) s)."
    if (Test-Path -LiteralPath $progress) { Write-Info 'progress.json conservé tel quel.' }

    Write-Host ''
    Write-Host 'Installation terminée.' -ForegroundColor Green
    foreach ($w in $script:Warnings) { Write-Host "Avertissement : $w" -ForegroundColor Yellow }
    Write-Host 'Lancer l''application :'
    Write-Host "    & `"$($uv.Path)`" run --project `"$appDir`" devsecops-dojo"
    if ($script:Proxy) { Write-Host 'Derrière un proxy, gardez UV_SYSTEM_CERTS=true et NO_PROXY=127.0.0.1,localhost pour les prochains lancements.' }
}

function Start-Installer {
    try {
        Invoke-Install
    }
    catch {
        $err = $_.Exception
        if ($err -isnot [InstallError]) {
            $err = New-InstallError "Erreur inattendue : $($err.Message)" @() $script:RouteText
        }
        Write-Host ''
        Write-Host (Format-InstallError $err $script:CurrentStep) -ForegroundColor Red
        $global:LASTEXITCODE = 1
        # Lancé comme fichier, le code de sortie compte ; collé via iex, `exit` fermerait la console de l'utilisateur.
        if ($PSCommandPath) { exit 1 }
    }
    finally {
        # Collé via iex, le script s'exécute dans la portée de la console : on lui rend sa préférence.
        if (-not $PSCommandPath) { $script:ErrorActionPreference = $script:SavedErrorActionPreference }
    }
}

if ($env:DEVSECOPS_DOJO_INSTALL_LIBONLY -ne '1') { Start-Installer }
