$ErrorActionPreference = 'Stop'

$credentialPath = Join-Path $env:LOCALAPPDATA 'DldResearchMcp\reader.credential'
$secure = Get-Content -LiteralPath $credentialPath -Raw | ConvertTo-SecureString
$password = [System.Net.NetworkCredential]::new('', $secure).Password
$encodedPassword = [uri]::EscapeDataString($password)
$databaseUrl = "postgresql://dld_mcp_reader.mhethfdsuvrgaodryqei:$encodedPassword@aws-1-eu-west-1.pooler.supabase.com:5432/postgres"
Set-Clipboard -Value $databaseUrl
Remove-Variable password, encodedPassword, databaseUrl
Write-Host "Read-only database URL copied to clipboard. Paste it into Render DLD_DATABASE_URL, then run: Set-Clipboard -Value ' '"
