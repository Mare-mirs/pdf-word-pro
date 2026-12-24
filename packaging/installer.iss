; Script Inno Setup 6 — PDF & Word Pro 2.0.0
; Installation utilisateur (sans élévation UAC) dans %LOCALAPPDATA%\Programs.
; Construction : ISCC.exe packaging\installer.iss
; Les chemins relatifs sont résolus depuis le dossier contenant ce script (packaging\).

#define MyAppName "PDF & Word Pro"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "Mare-mirs"
#define MyAppExeName "PDF_Word_Pro.exe"
#define MyAppURL "https://pdfwordpro.app"

[Setup]
AppId={{B7F2C9E4-6D31-4A85-9C0F-2E1D5A8B7340}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
UninstallDisplayName={#MyAppName} {#MyAppVersion}
UninstallDisplayIcon={app}\{#MyAppExeName}
OutputDir=..\dist
OutputBaseFilename=PDF_Word_Pro_Setup_2.0.0
SetupIconFile=..\resources\icons\app.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Installation par utilisateur : dossier inscriptible pour les préférences,
; journaux et fichiers temporaires (config/paths.py), aucun droit administrateur.
PrivilegesRequired=lowest
AllowNoIcons=yes
DisableProgramGroupPage=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "Créer un raccourci sur le Bureau"; GroupDescription: "Raccourcis :"; Flags: unchecked

[Files]
; Bundle autonome PyInstaller (onedir) : exécutable + _internal + ressources.
; Aucun secret n'est embarqué (vérifié en CI avant compilation).
Source: "..\dist\PDF_Word_Pro\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Modèles Tesseract portables : les placer où config/paths.py les attend
; ({app}\data\tessdata), en plus de la copie dans _internal\data\tessdata.
Source: "..\dist\PDF_Word_Pro\_internal\data\tessdata\*"; DestDir: "{app}\data\tessdata"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Désinstaller {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Lancer {#MyAppName} maintenant"; Flags: nowait postinstall skipifsilent
