; Inno Setup script for building PyPOLAR-<version>-Windows-Setup.exe on Windows.
; Prerequisites: run `python installer/build_app.py` on Windows to generate dist\PyPOLAR\
; Then compile this script with Inno Setup 6 (`iscc installer\windows_installer.iss`).

#define MyAppName "PyPOLAR"
#ifndef MyAppVersion
  #define MyAppVersion "3.0.1"
#endif
#define MyAppPublisher "Institut Fresnel / CNRS"
#define MyAppURL "https://www.fresnel.fr/polarimetry"
#define MyAppExeName "PyPOLAR.exe"

[Setup]
AppId={{8E9A7B2C-4D31-4A1E-9C4B-6F1A2B3C4D5E}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=PyPOLAR-{#MyAppVersion}-Windows-Setup
#if FileExists("LICENSE.rtf")
  LicenseFile=LICENSE.rtf
#else
  LicenseFile=..\LICENSE
#endif
SetupIconFile=..\pypolar\main_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
WizardSizePercent=130,135
ChangesAssociations=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\PyPOLAR\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\_internal\pypolar\main_icon.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\_internal\pypolar\main_icon.ico"; Tasks: desktopicon

[Registry]
; Associate .pyroi, .pyreg, and .pyfig with pyroi.ico, pyreg.ico, and pyfig.ico
; Also update legacy ProgIDs ("PyPOLAR ROI", etc.) so upgrades replace pre-existing icons.
Root: HKA; Subkey: "Software\Classes\.pyroi"; ValueType: string; ValueName: ""; ValueData: "PyPOLAR.ROI"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\.pyroi\OpenWithProgids"; ValueType: none; ValueName: "PyPOLAR.ROI"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\PyPOLAR.ROI"; ValueType: string; ValueName: ""; ValueData: "PyPOLAR ROI"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\PyPOLAR.ROI\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\_internal\pypolar\icons\pyroi.ico,0"
Root: HKA; Subkey: "Software\Classes\PyPOLAR.ROI\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\PyPOLAR ROI\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\_internal\pypolar\icons\pyroi.ico,0"; Flags: uninsdeletekey

Root: HKA; Subkey: "Software\Classes\.pyreg"; ValueType: string; ValueName: ""; ValueData: "PyPOLAR.Registration"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\.pyreg\OpenWithProgids"; ValueType: none; ValueName: "PyPOLAR.Registration"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\PyPOLAR.Registration"; ValueType: string; ValueName: ""; ValueData: "PyPOLAR Registration"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\PyPOLAR.Registration\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\_internal\pypolar\icons\pyreg.ico,0"
Root: HKA; Subkey: "Software\Classes\PyPOLAR.Registration\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\PyPOLAR Registration\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\_internal\pypolar\icons\pyreg.ico,0"; Flags: uninsdeletekey

Root: HKA; Subkey: "Software\Classes\.pyfig"; ValueType: string; ValueName: ""; ValueData: "PyPOLAR.Figure"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\.pyfig\OpenWithProgids"; ValueType: none; ValueName: "PyPOLAR.Figure"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\PyPOLAR.Figure"; ValueType: string; ValueName: ""; ValueData: "PyPOLAR Figure"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\PyPOLAR.Figure\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\_internal\pypolar\icons\pyfig.ico,0"
Root: HKA; Subkey: "Software\Classes\PyPOLAR.Figure\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\PyPOLAR Figure\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\_internal\pypolar\icons\pyfig.ico,0"; Flags: uninsdeletekey

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
