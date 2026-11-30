[Setup]
AppId={{288553C3-9D4A-4ED0-BD72-F21F876B6A98}
AppName=Beans Extractor
AppVersion=1.0.0
AppPublisher=CoffeeUnderFlow
AppPublisherURL=https://coffeeunderflow.in/
DefaultDirName={autopf}\Beans Extractor
DefaultGroupName=Beans Extractor
OutputDir=Output
OutputBaseFilename=BeansExtractor-1.0.0-Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\BeansExtractor.exe
CloseApplications=yes

; --- Modern UI & Branding ---
WizardStyle=modern
DisableWelcomePage=no
;WizardImageFile=wizard_banner.bmp
;WizardSmallImageFile=wizard_small.bmp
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