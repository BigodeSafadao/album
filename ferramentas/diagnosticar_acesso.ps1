# Diagnostico de "o Windows negou o acesso" (so LE; nao muda nada).
# Usado pelo diagnosticar_acesso.bat. O resultado vai para diagnostico-acesso.txt na pasta do app.
param(
    [string]$Pasta = "D:\BACKUP\2\Celular\Fotos do iCloud",
    [string]$Saida = "$PSScriptRoot\..\diagnostico-acesso.txt"
)
$linhas = New-Object System.Collections.Generic.List[string]
function L($t) { $linhas.Add([string]$t) }

$eu = [Security.Principal.WindowsIdentity]::GetCurrent()
L "Data: $(Get-Date -Format s)"
L "Usuario: $($eu.Name)  (SID $($eu.User.Value))"
L "Administrador agora: $(([Security.Principal.WindowsPrincipal]$eu).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator))"
L "Pasta: $Pasta"
try {
    $arqs = @(Get-ChildItem -LiteralPath $Pasta -File -Force -ErrorAction Stop | Select-Object -First 300)
} catch {
    L "Nao consegui listar a pasta: $($_.Exception.Message)"
    $arqs = @()
}
L "Arquivos olhados: $($arqs.Count)"
$cripto = @($arqs | Where-Object { $_.Attributes -band [IO.FileAttributes]::Encrypted }).Count
L "Criptografados (EFS): $cripto"
$ok = 0; $erros = @{}
foreach ($a in $arqs) {
    try { $f = [IO.File]::OpenRead($a.FullName); $f.Close(); $ok++ }
    catch {
        $m = if ($_.Exception.InnerException) { $_.Exception.InnerException.Message } else { $_.Exception.Message }
        $m = $m -replace [regex]::Escape($a.FullName), '<arquivo>'
        $erros[$m] = 1 + [int]$erros[$m]
    }
}
L "Abriram para leitura: $ok de $($arqs.Count)"
foreach ($e in $erros.GetEnumerator()) { L "  $($e.Value)x  $($e.Key)" }

$p = $arqs | Where-Object { -not ($_.Attributes -band [IO.FileAttributes]::Encrypted) } | Select-Object -First 1
if (-not $p) { $p = $arqs | Select-Object -First 1 }
if ($p) {
    L ""
    L "--- Primeiro arquivo: $($p.Name)  ($($p.Length) bytes)"
    L "Atributos: $($p.Attributes)"
    try { $acl = Get-Acl -LiteralPath $p.FullName -ErrorAction Stop; L "Dono: $($acl.Owner)"; L ($acl.Access | Format-Table IdentityReference, AccessControlType, FileSystemRights, IsInherited -AutoSize | Out-String) }
    catch { L "Get-Acl falhou: $($_.Exception.Message)" }
    L "--- icacls do arquivo"; (icacls $p.FullName 2>&1) | ForEach-Object { L $_ }
    L "--- cipher /c do arquivo"; (cipher /c $p.FullName 2>&1) | ForEach-Object { L $_ }
}
L ""
L "--- icacls da pasta"; (icacls $Pasta 2>&1) | ForEach-Object { L $_ }
L "--- Acesso controlado a pastas (protecao contra ransomware)"
try { $mp = Get-MpPreference -ErrorAction Stop; L "EnableControlledFolderAccess: $($mp.EnableControlledFolderAccess)" } catch { L "nao consegui ler: $($_.Exception.Message)" }
L "--- Volume D:"
try { $v = Get-Volume -DriveLetter D -ErrorAction Stop; L "Sistema de arquivos: $($v.FileSystem)  Rotulo: $($v.FileSystemLabel)" } catch { L "nao consegui ler: $($_.Exception.Message)" }

$linhas | Out-File -FilePath $Saida -Encoding utf8
