# Compiles the given Snake Game in memory with the VB compiler of .NET Framework 4 and
# starts the game (-Mode oyun) or the white box tests (-Mode test). No .exe file is written.
param([ValidateSet("oyun", "test")][string]$Mode = "oyun")

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$src = Join-Path $PSScriptRoot "orijinal\1-Odev-Snake_Game\Snake_Game"
$wpf = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\WPF"

$files = @((Join-Path $src "Form1.vb"), (Join-Path $src "Form1.Designer.vb"))
$files += if ($Mode -eq "oyun") { Join-Path $PSScriptRoot "Program.vb" } else { Join-Path $PSScriptRoot "SnakeTests.vb" }

$options = New-Object "System.Collections.Generic.Dictionary[string,string]"
$options.Add("CompilerVersion", "v4.0")
$provider = New-Object Microsoft.VisualBasic.VBCodeProvider($options)
$parameters = New-Object System.CodeDom.Compiler.CompilerParameters
$parameters.GenerateInMemory = $true
$parameters.CompilerOptions = "/optioninfer+ /rootnamespace:Snake_Game " +
    "/imports:System,System.Drawing,System.Windows.Forms,Microsoft.VisualBasic"
$references = @("System.dll", "System.Drawing.dll", "System.Windows.Forms.dll",
    (Join-Path $wpf "UIAutomationClient.dll"), (Join-Path $wpf "UIAutomationTypes.dll"),
    (Join-Path $wpf "WindowsBase.dll"))
$parameters.ReferencedAssemblies.AddRange([string[]]$references)

$result = $provider.CompileAssemblyFromFile($parameters, [string[]]$files)
if ($result.Errors.HasErrors) {
    $result.Errors | ForEach-Object { Write-Host $_.ToString() }
    exit 1
}
$entry = if ($Mode -eq "oyun") { "Snake_Game.Program" } else { "Snake_Game.SnakeTests" }
[void]$result.CompiledAssembly.GetType($entry).GetMethod("Main").Invoke($null, $null)
