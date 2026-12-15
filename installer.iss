#define MyAppVersion "1.0.2"

[Setup]
AppId={{288553C3-9D4A-4ED0-BD72-F21F876B6A98}
AppName=Beans Extractor
AppVersion={#MyAppVersion}
AppPublisher=CoffeeUnderFlow
AppPublisherURL=https://coffeeunderflow.in/beans-extractor
AppSupportURL=https://github.com/CoffeeUnderFlow/Beans-Extractor/issues
DefaultDirName={autopf}\Beans Extractor
DefaultGroupName=Beans Extractor
OutputDir=Output
OutputBaseFilename=BeansExtractor-{#MyAppVersion}-Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\BeansExtractor.exe
UninstallDisplayName=Beans Extractor
CloseApplications=yes
VersionInfoVersion={#MyAppVersion}
VersionInfoCompany=CoffeeUnderFlow
VersionInfoDescription=Beans Extractor Setup
VersionInfoProductName=Beans Extractor

; --- Modern UI & Branding ---
WizardStyle=modern dynamic
DisableWelcomePage=no
WizardImageFileDynamicDark=wizard\wizard_banner_164.bmp,wizard\wizard_banner_192.bmp,wizard\wizard_banner_246.bmp,wizard\wizard_banner_328.bmp
WizardImageBackColorDynamicDark=$0E0E0E
WizardSmallImageFileDynamicDark=wizard\wizard_small_dark_55.bmp,wizard\wizard_small_dark_64.bmp,wizard\wizard_small_dark_83.bmp,wizard\wizard_small_dark_110.bmp
WizardSmallImageBackColorDynamicDark=$202020
WizardImageStretch=no

; Shows the GPL on an info page after the Welcome screen
InfoBeforeFile=LICENSE

[Messages]
WelcomeLabel1=Welcome to Beans Extractor
WelcomeLabel2=This will install [name/ver] by CoffeeUnderFlow on your computer.%n%nClick Next to continue, or Cancel to exit Setup.

[Files]
Source: "dist\BeansExtractor\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "licenses\GPL-3.0.txt"; DestDir: "{app}\licenses"; Flags: ignoreversion

[Icons]
Name: "{group}\Beans Extractor"; Filename: "{app}\BeansExtractor.exe"
Name: "{group}\{cm:UninstallProgram,Beans Extractor}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Beans Extractor"; Filename: "{app}\BeansExtractor.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Run]
Filename: "{app}\BeansExtractor.exe"; Description: "{cm:LaunchProgram,Beans Extractor}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\*.log"
Type: filesandordirs; Name: "{app}\logs"
Type: filesandordirs; Name: "{app}\cache"

[Code]
// Settings, history and cookies live outside the install folder and are kept
// unless the user chooses to remove them. The default answer is No.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    if MsgBox('Also delete your Beans Extractor settings, history and cookies?',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      DelTree(ExpandConstant('{userappdata}\Beans Extractor'), True, True, True);
      DelTree(ExpandConstant('{localappdata}\Beans Extractor'), True, True, True);
    end;
end;
