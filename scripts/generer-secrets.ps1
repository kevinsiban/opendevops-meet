# Crée le fichier .env avec des clés aléatoires (Windows PowerShell).
# Usage, depuis le dossier meet :  powershell -ExecutionPolicy Bypass -File scripts\generer-secrets.ps1
# Le fichier .env existant n'est jamais écrasé. Aucune clé n'est affichée.

$ErrorActionPreference = 'Stop'
$racine = Split-Path -Parent $PSScriptRoot
$cible = Join-Path $racine '.env'
$modele = Join-Path $racine '.env.example'

if (Test-Path $cible) {
    Write-Host ".env existe déjà : rien n'a été modifié. Supprimez-le d'abord pour en générer un nouveau."
    exit 0
}

function Hex([int]$octets) {
    $b = New-Object byte[] $octets
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    return -join ($b | ForEach-Object { $_.ToString('x2') })
}

$texte = Get-Content $modele -Raw -Encoding UTF8
$texte = $texte -replace '(?m)^MEET_SECRET_KEY=.*$', ('MEET_SECRET_KEY=' + (Hex 32))
$texte = $texte -replace '(?m)^LIVEKIT_API_KEY=.*$', ('LIVEKIT_API_KEY=API' + (Hex 6))
$texte = $texte -replace '(?m)^LIVEKIT_API_SECRET=.*$', ('LIVEKIT_API_SECRET=' + (Hex 32))
# Adresse IP du poste sur le réseau local : le navigateur ET le service d'enregistrement
# (dans Docker) doivent pouvoir joindre LiveKit à cette adresse.
$ip = $null
try {
    $ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } |
        Select-Object -First 1).IPv4Address.IPAddress
} catch { }
if ($ip) {
    $texte = $texte -replace '(?m)^LIVEKIT_NODE_IP=.*$', ('LIVEKIT_NODE_IP=' + $ip)
    Write-Host "Adresse IP du poste retenue pour LiveKit : $ip"
} else {
    Write-Host "Adresse IP du poste introuvable : LIVEKIT_NODE_IP reste 127.0.0.1 (la visio marche, l'enregistrement non)."
}
[System.IO.File]::WriteAllText($cible, $texte, (New-Object System.Text.UTF8Encoding $false))
Write-Host ".env créé avec de nouvelles clés (réglé pour un essai local)."
