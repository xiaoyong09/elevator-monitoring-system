param(
    [Parameter(Mandatory = $true)]
    [string]$StageDir,
    [Parameter(Mandatory = $true)]
    [string]$TargetExe,
    [Parameter(Mandatory = $true)]
    [string]$SedFile
)

$content = @"
[Version]
Class=IEXPRESS
SEDVersion=3
[Options]
PackagePurpose=InstallApp
ShowInstallProgramWindow=1
HideExtractAnimation=0
UseLongFileName=1
InsideCompressed=1
CAB_FixedSize=0
CAB_ResvCodeSigning=0
RebootMode=N
InstallPrompt=
DisplayLicense=
FinishMessage=安装完成。程序将安装到 %LOCALAPPDATA%\Programs\ElevatorMonitor。
TargetName=$TargetExe
FriendlyName=Elevator Monitor Installer
AppLaunched=install_portable_package.bat
PostInstallCmd=<None>
AdminQuietInstCmd=install_portable_package.bat
UserQuietInstCmd=install_portable_package.bat
SourceFiles=SourceFiles
[SourceFiles]
SourceFiles0=$StageDir
[SourceFiles0]
install_portable_package.bat=
payload.zip=
README-使用说明.txt=
"@

Set-Content -LiteralPath $SedFile -Value $content -Encoding Ascii
