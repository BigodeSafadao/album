# Copia arquivos do celular para uma pasta temporaria do PC (o app confere e organiza depois).
# Parametros: -Aparelho <caminho do Shell> -Lista <arquivo .json com os caminhos> -Destino <pasta temporaria>
# Saida: uma linha JSON por arquivo: i = posicao na lista, ok, arquivo (ou erro).
# Nada e apagado do celular (CopyHere so copia).
param([string]$Aparelho, [string]$Lista, [string]$Destino)
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
# JSON so com ASCII (acentos viram \uXXXX): nao depende da codificacao do console.
function J($o) {
    $t = $o | ConvertTo-Json -Compress
    return [regex]::Replace($t, '[^\x00-\x7F]', { param($m) '\u{0:x4}' -f [int][char]$m.Value })
}
$sh = New-Object -ComObject Shell.Application
$dev = $null
foreach ($d in $sh.NameSpace(17).Items()) { if ([string]$d.Path -eq $Aparelho) { $dev = $d.GetFolder } }
if ($null -eq $dev) { Write-Output '{"erro":"aparelho"}'; exit 1 }
$itens = Get-Content -Raw -Encoding UTF8 $Lista | ConvertFrom-Json
$pastas = @{}

function Pasta($rel) {
    if ($pastas.ContainsKey($rel)) { return $pastas[$rel] }
    $atual = $dev
    foreach ($parte in $rel.Split('/')) {
        $prox = $null
        foreach ($it in $atual.Items()) { if ($it.IsFolder -and ([string]$it.Name) -eq $parte) { $prox = $it.GetFolder } }
        $atual = $prox
        if ($null -eq $atual) { break }
    }
    $mapa = @{}
    if ($null -ne $atual) { foreach ($it in $atual.Items()) { $mapa[[string]$it.Name] = $it } }
    $pastas[$rel] = $mapa
    return $mapa
}

$i = 0
foreach ($c in $itens) {
    $pos = $c.LastIndexOf('/')
    $nome = $c.Substring($pos + 1)
    $item = (Pasta $c.Substring(0, $pos))[$nome]
    if ($null -eq $item) {
        Write-Output (J ([ordered]@{ i = $i; ok = $false; erro = 'nao encontrado no celular' }))
        $i++; continue
    }
    $alvo = Join-Path $Destino ('{0:D6}' -f $i)
    New-Item -ItemType Directory -Force -Path $alvo | Out-Null
    $sh.NameSpace($alvo).CopyHere($item, 4 + 16 + 512 + 1024)
    # A copia do celular e assincrona: espera o arquivo aparecer e parar de crescer.
    $limite = (Get-Date).AddMinutes(15)
    $ultimo = -1; $iguais = 0; $arq = $null
    while ((Get-Date) -lt $limite) {
        Start-Sleep -Milliseconds 300
        $arq = Get-ChildItem -LiteralPath $alvo -File | Select-Object -First 1
        if ($null -eq $arq) { continue }
        $tam = $arq.Length
        if ($tam -gt 0 -and $tam -eq $ultimo) { $iguais++ } else { $iguais = 0 }
        $ultimo = $tam
        if ($iguais -ge 3) {
            try { $fs = [System.IO.File]::Open($arq.FullName, 'Open', 'Read', 'None'); $fs.Close(); break } catch { $iguais = 0 }
        }
    }
    if ($null -ne $arq -and $iguais -ge 3) {
        Write-Output (J ([ordered]@{ i = $i; ok = $true; arquivo = $arq.FullName }))
    } else {
        Write-Output (J ([ordered]@{ i = $i; ok = $false; erro = 'o celular demorou demais para mandar o arquivo' }))
    }
    [Console]::Out.Flush()
    $i++
}
