# Drives OpenAI batch rounds for R7 until both experiments finish. Log: r7\results\batch_driver.log
# Key read from the User env var at run time (never written to disk).
$env:OPENAI_API_KEY = [Environment]::GetEnvironmentVariable('OPENAI_API_KEY','User')
Set-Location $PSScriptRoot
$log = Join-Path $PSScriptRoot 'results\batch_driver.log'
$exps = @(@('np_calendar','r7_cal_m1'), @('np_meeting','r7_meet_m1'))
$done = @{}
while ($done.Count -lt $exps.Count) {
  foreach ($e in $exps) {
    if ($done[$e[1]]) { continue }
    $p = (python -I run_r7.py --backend openai --family $e[0] --experiment-id $e[1] --batch poll 2>&1 | Out-String)
    Add-Content $log ("{0} {1} POLL {2}" -f (Get-Date -Format s), $e[1], $p.Trim())
    if ($p -match "-> completed") {
      $i = (python -I run_r7.py --backend openai --family $e[0] --experiment-id $e[1] --max-cost-usd 20 --batch ingest 2>&1 | Out-String)
      Add-Content $log ("{0} {1} INGEST {2}" -f (Get-Date -Format s), $e[1], $i.Trim())
      if ($i -match "ALL RUNS COMPLETE") { $done[$e[1]] = $true; Add-Content $log "$($e[1]) FINISHED"; continue }
      if ($i -match "COST GUARD") { $done[$e[1]] = $true; Add-Content $log "$($e[1]) STOPPED BY COST GUARD"; continue }
      for ($k = 0; $k -lt 5; $k++) {
        $s = (python -I run_r7.py --backend openai --family $e[0] --experiment-id $e[1] --max-cost-usd 20 --batch submit 2>&1 | Out-String)
        Add-Content $log ("{0} {1} SUBMIT {2}" -f (Get-Date -Format s), $e[1], $s.Trim())
        if ($s -match "submitted") { break }
        Start-Sleep 120
      }
    } elseif ($p -match "failed|expired|cancel|COST GUARD") {
      Add-Content $log "$($e[1]) PROBLEM: $p"
    }
  }
  Start-Sleep 600
}
Add-Content $log "ALL BATCHES FINISHED"
