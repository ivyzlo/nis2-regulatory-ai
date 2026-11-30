param(
    [ValidateSet('check', 'pull', 'smoke', 'final', 'export')] [string]$Step = 'check',
    [string[]]$Models = @('mistral:latest', 'llama3.1:8b', 'qwen2.5:7b'),
    [string]$Dataset = '.\data\final-dataset.json',
    [string[]]$EvidenceFiles = @('.\data\evidence\five-country-development-20261112.json', '.\data\evidence\draft-additions-20261112.json'),
    [string]$Corpus = '.\data\final-corpus.json',
    [string[]]$RepeatIds = @(),
    [string]$Tag = (Get-Date -Format 'yyyyMMdd-HHmm')
)
$ErrorActionPreference = 'Stop'
# 'powershell -File' passes 'A,B,C' as one string: split it into separate IDs.
$RepeatIds = @($RepeatIds | ForEach-Object { $_ -split '[,\s]+' } | Where-Object { $_ })
Set-Location $PSScriptRoot
$py = '.\.venv\Scripts\python.exe'
New-Item -ItemType Directory -Force .\logs | Out-Null
$log = ".\logs\$Step-$Tag.log"
function Run([string]$label, [scriptblock]$block) {
    Write-Host "== $label" -ForegroundColor Cyan
    $ErrorActionPreference = 'Continue'  
    & $block 2>&1 | Tee-Object -FilePath $log -Append
    if ($LASTEXITCODE -ne 0) { throw "$label failed (exit $LASTEXITCODE). See $log" }
}

switch ($Step) {
    'check' {
        Run 'Unit tests' { & $py -m unittest discover -s .\eval\tests }
        Write-Host '== Input readiness (informational; exit 1 just means NOT READY yet)' -ForegroundColor Cyan
        & $py .\eval\check_inputs.py --dataset $Dataset --evidence @EvidenceFiles 2>&1 | Tee-Object -FilePath $log -Append
    }
    'pull' {
        foreach ($m in $Models) { Run "Pull $m" { ollama pull $m } }
        Run 'Installed models' { ollama list }
    }
    'smoke' {
        # Timing and feasibility only for Belgian development questions, all models, both modes.
        Run 'Smoke run' { & $py .\eval\run_eval.py --models @Models --mode both --country Belgium `
                --dataset .\data\belgium-development-20261112.json --evidence .\data\evidence\belgium-development-20261112.json }
    }
    'final' {
        if ($RepeatIds.Count -ne 6) { throw 'Pass the six repeat IDs proposed by -Step check (record them before running).' }
        if (-not (Test-Path $Corpus)) {
            Run 'Combine corpus' { & $py .\eval\check_inputs.py --dataset $Dataset --evidence @EvidenceFiles --write-corpus $Corpus }
        }
        Run 'Final validation' { & $py .\eval\run_eval.py --models @Models --mode both --dataset $Dataset --evidence $Corpus `
                --split test --phase final --repeats 3 --repeat-ids @RepeatIds --validate-only }
        Run 'Final run' { & $py .\eval\run_eval.py --models @Models --mode both --dataset $Dataset --evidence $Corpus `
                --split test --phase final --repeats 3 --repeat-ids @RepeatIds }
        Write-Host 'Done. Now run -Step export.'
    }
    'export' {
        # Uses every final-phase run directory.
        $runs = Get-ChildItem .\results -Directory | Where-Object {
            (Test-Path "$($_.FullName)\config.json") -and ((Get-Content "$($_.FullName)\config.json" -Raw | ConvertFrom-Json).phase -eq 'final')
        } | ForEach-Object { $_.FullName }
        if (-not $runs) { throw 'No final runs found.' }
        Run 'Review sheet' { & $py .\eval\analyze.py export --runs @runs --out ".\reviews\final-review-$Tag.csv" }
        Run 'Unscored status tables' { & $py .\eval\analyze.py summarize --runs @runs --out ".\analysis\final-unscored-$Tag" }
        Write-Host "Score .\reviews\final-review-$Tag.csv, then:"
        Write-Host "$py .\eval\analyze.py summarize --runs <same runs> --reviews .\reviews\final-review-$Tag.csv --out .\analysis\final-scored"
    }
}
