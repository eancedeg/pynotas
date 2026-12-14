; Instalador de PyNotas para Windows (Inno Setup 6).
; Se compila en GitHub Actions: ISCC /DVersion=X.Y.Z packaging\pynotas.iss
; Toma el ejecutable de PyInstaller de dist\PyNotas y deja el instalador en dist\instalador.

#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
; El AppId no debe cambiar nunca: así una versión nueva reemplaza a la anterior.
AppId={{27CF1FCA-3D60-469A-A67B-4B94B0DA4F8F}
AppName=PyNotas
AppVersion={#Version}
AppVerName=PyNotas {#Version}
AppPublisher=eancedeg
AppPublisherURL=https://github.com/eancedeg/pynotas
DefaultDirName={autopf}\PyNotas
DefaultGroupName=PyNotas
DisableProgramGroupPage=yes
; Se puede instalar sin permisos de administrador (solo para el usuario actual).
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\instalador
OutputBaseFilename=PyNotas-{#Version}-instalador-windows
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\PyNotas.exe
; Cierra PyNotas si está abierto al actualizar.
CloseApplications=yes

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"

[Files]
Source: "..\dist\PyNotas\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\PyNotas"; Filename: "{app}\PyNotas.exe"
Name: "{group}\Desinstalar PyNotas"; Filename: "{uninstallexe}"
Name: "{autodesktop}\PyNotas"; Filename: "{app}\PyNotas.exe"; Tasks: escritorio

[Run]
Filename: "{app}\PyNotas.exe"; Description: "Abrir PyNotas"; Flags: nowait postinstall skipifsilent

; Los datos (notas.db, configuración) no están en {app}: desinstalar no los borra.
