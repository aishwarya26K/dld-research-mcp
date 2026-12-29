$ErrorActionPreference = 'Stop'
$credentialPath = Join-Path $env:LOCALAPPDATA 'DldResearchMcp\reader.credential'
$secure = Get-Content -LiteralPath $credentialPath -Raw | ConvertTo-SecureString
$password = [System.Net.NetworkCredential]::new('', $secure).Password
$hostName = 'aws-1-eu-west-1.pooler.supabase.com'
$hostAddress = (Resolve-DnsName $hostName -Type A | Where-Object IPAddress | Select-Object -First 1 -ExpandProperty IPAddress)
if (-not $hostAddress) { throw 'Supabase pooler DNS lookup failed' }
$env:DLD_DATABASE_URL = 'postgresql://dld_mcp_reader.mhethfdsuvrgaodryqei:' + [uri]::EscapeDataString($password) + '@' + $hostName + ':5432/postgres?hostaddr=' + $hostAddress
Remove-Variable password
& 'C:\Users\ASUS\AppData\Local\Programs\Python\Python311\python.exe' -m dld_mcp.server
