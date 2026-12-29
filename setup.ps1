# Sets up Svara TalkBack on this computer.
param([switch]$SkipModel)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$nvda = "nvda_2026.3.3.exe"

function Step($what, [scriptblock]$work) {
    Write-Host "`n$what"
    $global:LASTEXITCODE = 0
    & $work
    if ($LASTEXITCODE) { throw "This step did not finish: $what" }
}

function HasToken {
    $env:HF_TOKEN -or ((Test-Path .env) -and (Select-String -Path .env -Pattern '^\s*HF_TOKEN\s*=\s*\S' -Quiet))
}

try {
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        throw "Install uv first, then run this again: https://docs.astral.sh/uv/getting-started/installation/"
    }
    Step "1 of 4. Getting the Python packages." { uv sync --frozen }
    if (-not $SkipModel) {
        if (-not (HasToken)) {
            if (-not (Test-Path .env)) { Copy-Item .env.example .env }
            Write-Host "`nNotepad opens now. Paste your Hugging Face token after HF_TOKEN= then save and close it."
            Start-Process notepad.exe -ArgumentList "`"$PSScriptRoot\.env`"" -Wait
            if (-not (HasToken)) { throw "There is no token in the file .env yet. Run this again to add it." }
        }
        Step "2 of 4. Getting the voice model, about 1.7 GB." { uv run --frozen -m svara_fast.download }
        if (-not (Test-Path models\svara-fast\codec.onnx)) {
            Step "3 of 4. Preparing the voice model." { uv run --frozen -m svara_fast.convert quick }
        }
    }
    Step "4 of 4. Building the app." {
        if (Test-Path SvaraTalkBack\program\nvda.exe) { uv run --frozen -m svara_reader.build; return }
        New-Item -ItemType Directory -Force outputs | Out-Null
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $ProgressPreference = "SilentlyContinue"
        Invoke-WebRequest -UseBasicParsing "https://github.com/nvaccess/nvda/releases/download/release-2026.3.3/$nvda" -OutFile "outputs\$nvda"
        uv run --frozen -m svara_reader.build "outputs\$nvda"
    }
    Write-Host "`nReady. Open SvaraTalkBack\Svara TalkBack Control.exe to start."
} catch {
    Write-Host "`nSetup stopped. $($_.Exception.Message)"
    exit 1
}
