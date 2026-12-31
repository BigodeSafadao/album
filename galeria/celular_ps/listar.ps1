# Lista celulares/cameras conectados pelo cabo (iPhone, Android): aparecem como "dispositivos portateis"
# em "Este Computador". Saida: uma linha JSON por aparelho. So LE: nao altera nada no celular.
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
# JSON so com ASCII (acentos viram \uXXXX): nao depende da codificacao do console.
function J($o) {
    $t = $o | ConvertTo-Json -Compress
    return [regex]::Replace($t, '[^\x00-\x7F]', { param($m) '\u{0:x4}' -f [int][char]$m.Value })
}
$sh = New-Object -ComObject Shell.Application
$pc = $sh.NameSpace(17)
foreach ($d in $pc.Items()) {
    $p = [string]$d.Path
    if (-not $d.IsFolder) { continue }
    if ($p -match '^[A-Za-z]:\\' -or $p -match '^\\\\[^?]') { continue }   # discos e pastas de rede
    $f = $d.GetFolder
    if ($null -eq $f) { continue }
    $arm = @()
    foreach ($s in $f.Items()) { if ($s.IsFolder) { $arm += [string]$s.Name } }
    $o = [ordered]@{ nome = [string]$d.Name; caminho = $p; armazenamentos = $arm }
    Write-Output (J $o)
}
