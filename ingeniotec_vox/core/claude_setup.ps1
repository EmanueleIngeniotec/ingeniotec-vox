# Ingeniotec Vox: installa Claude Code con l'installer ufficiale e collega l'account.
# Gira sempre come l'utente che userà Vox (Claude Code si installa per utente):
# lo lancia setup.exe ("come l'utente originale") oppure Vox al primo avvio.
# Uso: powershell -NoProfile -ExecutionPolicy Bypass -File claude_setup.ps1
# Con -Aggiorna porta Claude Code all'ultima versione (pulsante «Aggiorna Claude»).
param([switch]$Aggiorna)
$ErrorActionPreference = "Continue"
try {
    $Host.UI.RawUI.WindowTitle = "Ingeniotec Vox - Claude Code"
    # blu su ogni PC: la guida e i messaggi di Vox la chiamano «finestra blu»
    $Host.UI.RawUI.BackgroundColor = "DarkBlue"
    $Host.UI.RawUI.ForegroundColor = "White"
    Clear-Host
} catch {}

function Find-Claude {
    $c = Get-Command claude -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    $p = Join-Path $env:USERPROFILE ".local\bin\claude.exe"
    if (Test-Path $p) { return $p }
    return $null
}

function Get-AuthStatus($exe) {
    try { return (& $exe auth status 2>$null | Out-String | ConvertFrom-Json) } catch { return $null }
}

function Stop-Here($code) {
    Write-Host ""
    Read-Host "Premi Invio per chiudere questa finestra" | Out-Null
    exit $code
}

function Get-ClaudeVersion($exe) {
    try { return ((& $exe --version 2>$null | Out-String).Trim() -split "\s+")[0] } catch { return "" }
}

# File reale di Claude Code: WinGet mette nel PATH un collegamento
function Get-RealPath($path) {
    try {
        $i = Get-Item -LiteralPath $path -ErrorAction Stop
        if ($i.LinkType -and $i.Target) { return [string](@($i.Target)[0]) }
        return $i.FullName
    } catch { return $path }
}

# Ultima versione pubblicata, dallo stesso indirizzo dell'installer ufficiale ("" se non si legge)
function Get-LatestVersion {
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072
        $r = "$(Invoke-RestMethod https://downloads.claude.ai/claude-code-releases/latest -TimeoutSec 5 -UserAgent 'Mozilla/5.0')".Trim()
        if ($r -match "^\d+\.\d+\.\d+$") { return $r }
    } catch {}
    return ""
}

function Test-Older($a, $b) {
    try { return [version]$a -lt [version]$b } catch { return $false }
}

function Update-Claude($exe) {
    $real = Get-RealPath $exe
    $prima = Get-ClaudeVersion $exe
    Write-Host "Ingeniotec Vox - aggiornamento di Claude" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "Versione installata: $prima"

    # Windows non sostituisce un programma aperto. Si guarda solo questo claude.exe, non l'app
    # Claude (altro programma con lo stesso nome), e non si chiude niente da soli.
    while ($true) {
        $aperti = @(Get-Process claude -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $real })
        if ($aperti.Count -eq 0) { break }
        Write-Host ""
        Write-Host "Claude è aperto in un'altra finestra e non si può aggiornare mentre è in uso." -ForegroundColor Yellow
        Write-Host "Chiudi le altre finestre di Claude (finisci prima quello che stavi facendo)."
        $r = Read-Host "Poi premi Invio qui per riprovare, oppure scrivi N per lasciar perdere"
        if ($r -match "^\s*[nN]") { Write-Host "Aggiornamento rimandato: Vox funziona lo stesso."; Stop-Here 3 }
    }

    Write-Host "Cerco e scarico l'ultima versione: può volerci qualche minuto, non chiudere questa finestra..."
    Write-Host ""
    $global:LASTEXITCODE = 0
    if ($real -like "*\WinGet\*") {
        & winget upgrade --id Anthropic.ClaudeCode --exact --accept-source-agreements --accept-package-agreements --disable-interactivity
        # 0x8A15002B: nessun aggiornamento, è già l'ultima versione
        $ok = ($LASTEXITCODE -eq 0) -or ($LASTEXITCODE -eq -1978335189)
    } elseif ($real -like "*\npm\*" -or $real -like "*.cmd" -or $real -like "*.ps1") {
        & npm install -g "@anthropic-ai/claude-code@latest"
        $ok = $LASTEXITCODE -eq 0
    } else {
        & $exe update
        $ok = $LASTEXITCODE -eq 0
    }
    $codice = $LASTEXITCODE

    $exe = Find-Claude
    $dopo = if ($exe) { Get-ClaudeVersion $exe } else { "" }
    Write-Host ""
    if ($ok -and $dopo) {
        $dir = Join-Path $env:LOCALAPPDATA "Ingeniotec Vox"
        New-Item -ItemType Directory -Force $dir | Out-Null
        $ultima = Get-LatestVersion
        Set-Content -LiteralPath (Join-Path $dir "claude_aggiornato.txt") -Value @($dopo, $ultima) -Encoding UTF8
        if ($dopo -ne $prima) { Write-Host "Claude è passato dalla versione $prima alla $dopo." -ForegroundColor Green }
        if ($ultima -and (Test-Older $dopo $ultima)) {
            Write-Host "È già uscita la versione $ultima, ma su questo PC non si può ancora installare:" -ForegroundColor Yellow
            Write-Host "di solito arriva in pochi giorni. Vox funziona lo stesso con la $dopo e te lo ricorderà." -ForegroundColor Yellow
        } elseif ($dopo -eq $prima -and $ultima) {
            Write-Host "Claude era già all'ultima versione ($dopo)." -ForegroundColor Green
        } elseif ($dopo -eq $prima) {
            Write-Host "Nessun aggiornamento trovato: resta la versione $dopo." -ForegroundColor Green
        }
        Write-Host "Fatto: ora puoi chiudere questa finestra." -ForegroundColor Green
        Stop-Here 0
    }
    $msg = "Ingeniotec Vox: non riesco ad aggiornare Claude Code su questo PC ($env:COMPUTERNAME). " +
           "Versione installata: $prima. Percorso: $real. Codice di errore: $codice. " +
           "Si può aggiornare Claude Code all'ultima versione? Istruzioni: https://code.claude.com/docs/en/setup"
    Write-Host "L'aggiornamento non è riuscito. Vox funziona lo stesso con la versione che c'è." -ForegroundColor Yellow
    Write-Host "Controlla la connessione a internet e riprova. Se non va, manda questo messaggio all'IT:"
    Write-Host ""
    Write-Host $msg
    try { Set-Clipboard -Value $msg; Write-Host ""; Write-Host "(è già copiato: nella mail premi Ctrl+V)" } catch {}
    Stop-Here 4
}

$exe = Find-Claude
if ($exe -and -not (Get-ClaudeVersion $exe)) {
    Write-Host "Claude Code è installato ma non risponde: lo reinstallo." -ForegroundColor Yellow
    $exe = $null
}
if ($Aggiorna -and $exe) { Update-Claude $exe }
if ($exe) {
    Write-Host "Claude Code è già installato: $exe"
} else {
    Write-Host "Installazione di Claude Code con l'installer ufficiale Anthropic (serve internet)..."
    try {
        Invoke-RestMethod https://claude.ai/install.ps1 | Invoke-Expression
    } catch {
        Write-Host "Download non riuscito: $($_.Exception.Message)" -ForegroundColor Red
    }
    # quello appena installato viene prima di un'altra copia rovinata nel PATH
    $nuovo = Join-Path $env:USERPROFILE ".local\bin\claude.exe"
    $exe = if ((Test-Path $nuovo) -and (Get-ClaudeVersion $nuovo)) { $nuovo } else { Find-Claude }
    if (-not $exe -or -not (Get-ClaudeVersion $exe)) {
        Write-Host ""
        Write-Host "Claude Code non risulta installato." -ForegroundColor Red
        Write-Host "Controlla la connessione a internet e riprova da Vox con «Installa e collega Claude»,"
        Write-Host "oppure chiedi all'IT di installarlo (https://claude.com/claude-code)."
        Stop-Here 1
    }
    Write-Host "Claude Code installato: $exe" -ForegroundColor Green
}

$st = Get-AuthStatus $exe
if ($st -and $st.loggedIn) {
    Write-Host "Account già collegato: $($st.email)" -ForegroundColor Green
    Stop-Here 0
}

Write-Host ""
Write-Host "Ora colleghiamo l'account Claude." -ForegroundColor Cyan
Write-Host "Si aprirà il browser: accedi con l'account Claude aziendale e conferma."
Write-Host "Se il browser non si apre, copia nel browser l'indirizzo che compare qui sotto."
Write-Host ""
& $exe auth login

$st = Get-AuthStatus $exe
Write-Host ""
if ($st -and $st.loggedIn) {
    Write-Host "Fatto: collegato come $($st.email). Puoi chiudere questa finestra e usare Vox." -ForegroundColor Green
    Stop-Here 0
}
Write-Host "L'account non risulta collegato. Potrai farlo più tardi da Vox con «Installa e collega Claude»." -ForegroundColor Yellow
Stop-Here 2
