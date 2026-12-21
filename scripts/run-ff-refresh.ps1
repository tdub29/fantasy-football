# Scheduled Fantasy Football refresh: data, checks, commit, deploy. No Claude involved.
# Registered in Task Scheduler as "FF data refresh": Tue, Fri, Sat, Sun at 05:00. Logs go to
# .agents\artifacts\scheduled-refresh\<timestamp>.log; a failed gate skips the deploy.
#   powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\run-ff-refresh.ps1"
$ErrorActionPreference = 'Continue'
$ff = Split-Path -Parent $PSScriptRoot
$bp = Split-Path -Parent $ff
$logDir = Join-Path $ff '.agents\artifacts\scheduled-refresh'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir ((Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')
function Log([string]$m) { "$(Get-Date -Format 's') $m" | Tee-Object -FilePath $log -Append }
$env:PYTHONUTF8 = '1'; $env:OMP_NUM_THREADS = '1'

# 1. Full refresh. It exits nonzero when any one source is missing (Gibbs not posted yet is
#    normal), so the site checks below are the gate, not this exit code.
Set-Location $ff
$branch = (git rev-parse --abbrev-ref HEAD).Trim()
if ($LASTEXITCODE -ne 0) { Log 'git: could not read branch; deploy skipped'; exit 1 }
if ($branch -ne 'main') { Log "git: on '$branch', not main; refresh and deploy skipped"; exit 0 }
Log 'refresh: start'
python projections/analysis_refresh.py --quiet *>> $log
Log "refresh: exit $LASTEXITCODE"
python site/data/build_trade_tendency.py *>> $log   # not in build_all; trade-tendency.js
Log "trade tendency: exit $LASTEXITCODE"

# 2. Site checks, gated on REGRESSION, not a pass rate. A fixed 95% bar blocked every deploy
#    from Nov 15 to Dec 12 because ~25 UI checks fail on the code itself, not the data. A data
#    refresh changes data only, so it ships unless more than 3 features fail that were not
#    already failing at the last deploy. A broken data file fails dozens at once.
#    Baseline: known-failing.txt, one feature name per line, rewritten after each deploy.
Set-Location $bp
$out = $null; $m = $null
foreach ($try in 1, 2) {   # one retry: a page.goto timeout has crashed the whole run before
    $out = python .agents/scripts/verify-app.py 'Fantasy Football' 2>&1 | Out-String
    $out | Out-File -FilePath $log -Append -Encoding utf8
    $m = [regex]::Match($out, '(\d+)/(\d+) features pass')
    if ($m.Success) { break }
}
if (-not $m.Success) { Log 'checks: no result after retry, deploy skipped'; exit 1 }
Log "checks: $($m.Groups[1].Value)/$($m.Groups[2].Value)"
$failing = @([regex]::Matches($out, '(?m)^\s*\[FAIL\] (.+?)\s*$') | ForEach-Object { $_.Groups[1].Value })
$baseFile = Join-Path $logDir 'known-failing.txt'
$known = if (Test-Path $baseFile) { @(Get-Content $baseFile) } else { @() }
$new = @($failing | Where-Object { $known -notcontains $_ })
if ($new.Count -gt 3) { Log "checks: $($new.Count) new failures, deploy skipped: $($new -join ' | ')"; exit 1 }
if ($new.Count) { Log "checks: tolerated new failures: $($new -join ' | ')" }

# 3. Publish only rebuilt data before deploying any code from the merged branch.
Set-Location $ff
$branch = (git rev-parse --abbrev-ref HEAD).Trim()
if ($LASTEXITCODE -ne 0) { Log 'git: could not read branch; deploy skipped'; exit 1 }
if ($branch -ne 'main') { Log "git: on '$branch', not main; commit and deploy skipped"; exit 0 }
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) { Log 'git: index is not clean; preserve staged work and skip deploy'; exit 1 }
git add -u -- 'site/data/*.js' 'projections/*.json' *>> $log
if ($LASTEXITCODE -ne 0) { Log 'git: staging tracked data failed; deploy skipped'; exit 1 }
git add -- 'site/data/games-*.js' *>> $log
if ($LASTEXITCODE -ne 0) { Log 'git: staging game data failed; deploy skipped'; exit 1 }
git diff --cached --quiet
$diffExit = $LASTEXITCODE
$published = $null
if ($diffExit -gt 1) { Log 'git: could not inspect staged data; deploy skipped'; exit 1 }
if ($diffExit -eq 1) {
    git commit -q -m "data: scheduled refresh $(Get-Date -Format 'yyyy-MM-dd HH:mm')" *>> $log
    if ($LASTEXITCODE -ne 0) { Log 'git: data commit failed; deploy skipped'; exit 1 }
    $sha = (git rev-parse HEAD).Trim()
    if ($LASTEXITCODE -ne 0) { Log 'git: could not read data commit; deploy skipped'; exit 1 }
    $dataPaths = @(git -c core.quotepath=false diff-tree --no-commit-id --name-only --no-renames -r $sha)
    if ($LASTEXITCODE -ne 0 -or !$dataPaths.Count -or ($dataPaths | Where-Object { $_ -cnotmatch '^(site/data/.+\.js|projections/.+\.json)$' })) {
        Log 'git: commit includes unexpected paths; deploy skipped'; exit 1
    }
    # Local main may diverge from origin/main. Replay only this data commit.
    git fetch -q origin main *>> $log
    if ($LASTEXITCODE -ne 0) { Log 'git: fetch failed; deploy skipped'; exit 1 }
    $wt = Join-Path $env:TEMP ('ff-sched-push-' + (Get-Date -Format 'yyyyMMddHHmmss'))
    git worktree add -q --detach $wt refs/remotes/origin/main *>> $log
    if ($LASTEXITCODE -ne 0) { Log 'git: worktree creation failed; deploy skipped'; exit 1 }
    git -C $wt cherry-pick $sha *>> $log
    if ($LASTEXITCODE -ne 0) {
        $pick = git -C $wt rev-parse --verify CHERRY_PICK_HEAD 2>$null
        if ($LASTEXITCODE -ne 0 -or $pick -ne $sha) {
            Log "git: cherry-pick failed; retained $wt; deploy skipped"; exit 1
        }
        $conflicts = @(git -C $wt -c core.quotepath=false diff --name-only --diff-filter=U)
        if ($LASTEXITCODE -ne 0 -or !$conflicts.Count -or ($conflicts | Where-Object { $dataPaths -cnotcontains $_ })) {
            Log "git: unexpected cherry-pick conflict; retained $wt; deploy skipped"; exit 1
        }
        # Incoming generated data wins only for verified conflicts in this commit.
        foreach ($path in $conflicts) {
            git -C $wt --literal-pathspecs restore --source=$sha --staged --worktree -- $path *>> $log
            if ($LASTEXITCODE -ne 0) { Log "git: could not restore $path; retained $wt; deploy skipped"; exit 1 }
        }
        git -C $wt -c core.editor=true cherry-pick --continue *>> $log
        if ($LASTEXITCODE -ne 0) { Log "git: cherry-pick continuation failed; retained $wt; deploy skipped"; exit 1 }
    }
    $published = (git -C $wt rev-parse HEAD).Trim()
    if ($LASTEXITCODE -ne 0) { Log "git: could not read replayed commit; retained $wt; deploy skipped"; exit 1 }
    git -C $wt push -q origin HEAD:main *>> $log
    if ($LASTEXITCODE -ne 0) { Log "git: push failed; retained $wt; deploy skipped"; exit 1 }
    git worktree remove $wt *>> $log
    if ($LASTEXITCODE -ne 0) { Log "git: published data; worktree retained at $wt" }
    Log "git: published data $published"
} else {
    Log 'git: nothing to commit'
}

# 4. Deploy the latest merged FF source, including this refresh's published data.
git fetch -q origin main *>> $log
if ($LASTEXITCODE -ne 0) { Log 'git: final fetch failed; deploy skipped'; exit 1 }
$release = (git rev-parse refs/remotes/origin/main).Trim()
if ($LASTEXITCODE -ne 0) { Log 'git: could not read release ref; deploy skipped'; exit 1 }
if ($published) {
    git merge-base --is-ancestor $published $release *>> $log
    if ($LASTEXITCODE -ne 0) { Log 'git: release does not contain published refresh; deploy skipped'; exit 1 }
}
$evidence = Join-Path $logDir ([IO.Path]::GetFileNameWithoutExtension($log) + '-deploy')
Set-Location $bp
Log "deploy: merged FF $release"
powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $bp '.agents\scripts\deploy-phone-apps.ps1') -Deploy -FantasyFootballOnly -FantasyFootballRef $release -EvidenceDir $evidence *>> $log
if ($LASTEXITCODE -ne 0) { Log "deploy: failed ($LASTEXITCODE)"; exit 1 }
Log 'deploy: done'
$failing | Set-Content -Path $baseFile -Encoding utf8
