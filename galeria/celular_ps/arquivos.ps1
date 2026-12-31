# Lista as fotos e videos de um celular. Parametros: -Aparelho <caminho do Shell> -Raizes "DCIM|Pictures|..."
# Saida: uma linha JSON por arquivo: c = caminho dentro do celular, t = tamanho, m = data de modificacao.
# So LE: nao altera nada no celular.
param([string]$Aparelho, [string]$Raizes)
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
$pular = @('.thumbnails', 'thumbnails', 'sent', 'private', 'cache', '.trashed', '.trash', 'statuses', '.statuses')

function Listar($pasta, $rel) {
    foreach ($it in $pasta.Items()) {
        $nome = [string]$it.Name
        if ($it.IsFolder) {
            if ($nome.StartsWith('.') -or $pular -contains $nome.ToLower()) { continue }
            $sub = $it.GetFolder
            if ($null -ne $sub) { Listar $sub ($rel + '/' + $nome) }
        } else {
            $t = $it.ExtendedProperty('System.Size')
            if (-not $t) { $t = $it.Size }
            $m = ''
            try { $m = ([datetime]$it.ModifyDate).ToString('yyyy-MM-ddTHH:mm:ss') } catch { }
            $o = [ordered]@{ c = ($rel + '/' + $nome); t = [int64]$t; m = $m }
            Write-Output (J $o)
        }
    }
}

foreach ($arm in $dev.Items()) {
    if (-not $arm.IsFolder) { continue }
    $raizArm = $arm.GetFolder
    foreach ($raiz in $Raizes.Split('|')) {
        $atual = $raizArm
        foreach ($parte in $raiz.Split('/')) {
            $prox = $null
            foreach ($it in $atual.Items()) { if ($it.IsFolder -and ([string]$it.Name) -ieq $parte) { $prox = $it.GetFolder } }
            $atual = $prox
            if ($null -eq $atual) { break }
        }
        if ($null -ne $atual) { Listar $atual ([string]$arm.Name + '/' + $raiz) }
    }
}
