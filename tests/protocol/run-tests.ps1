# Run the deterministic cross-review protocol suite (Windows / PowerShell path).
#
#   pwsh -NoProfile -File tests/protocol/run-tests.ps1

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
& python -m unittest discover -s $here -p 'test_*.py' -v
exit $LASTEXITCODE
