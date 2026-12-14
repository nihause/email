; Instalador do Email para Windows (avancar, avancar, concluir). Instala por usuario, sem administrador.
; Contas, contatos e preferencias ficam em %APPDATA%\SistemaEmail e nao sao tocados por atualizacao.
; Gerado por tools/empacotar.py com o Inno Setup 6 (ISCC): /DAppVersion /DSourceDir /DOutputDir /DIcone
[Setup]
AppId={{B3E1C0A2-5D7F-4E89-A1B6-2F4C8D9E0A13}
AppName=Email
AppVersion={#AppVersion}
AppPublisher=RODSOFT
AppPublisherURL=https://rodsoft.com.br
AppSupportURL=https://rodsoft.com.br/suporte.php
DefaultDirName={localappdata}\Programs\Email
DefaultGroupName=Email
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#OutputDir}
OutputBaseFilename=Email-{#AppVersion}-Setup
SetupIconFile={#Icone}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
UninstallDisplayName=Email
UninstallDisplayIcon={app}\Email.exe
VersionInfoVersion={#AppVersion}.0
VersionInfoProductName=Email
VersionInfoCompany=RODSOFT

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"

[InstallDelete]
; arquivos de uma versao anterior que nao existam mais
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Email"; Filename: "{app}\Email.exe"; WorkingDir: "{app}"
Name: "{group}\Desinstalar o Email"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Email"; Filename: "{app}\Email.exe"; Tasks: desktopicon; WorkingDir: "{app}"

[Run]
Filename: "{app}\Email.exe"; Description: "Abrir o Email"; Flags: nowait postinstall skipifsilent; Check: not IsUpdate
Filename: "{app}\Email.exe"; Flags: nowait; Check: IsUpdate

[Code]
function OpenProcess(DesiredAccess: LongWord; InheritHandle: Boolean; ProcessId: LongWord): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: LongWord): LongWord;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

{ Atualizacao disparada pelo proprio programa: ele passa o seu PID para o instalador esperar que ele feche. }
function IsUpdate: Boolean;
begin
  Result := StrToIntDef(ExpandConstant('{param:EMAILWAITPID|0}'), 0) > 0;
end;

function InitializeSetup: Boolean;
var
  Pid: Integer;
  Handle: THandle;
begin
  Result := True;
  Pid := StrToIntDef(ExpandConstant('{param:EMAILWAITPID|0}'), 0);
  if Pid > 0 then begin
    Handle := OpenProcess($00100000, False, Pid);
    if Handle <> 0 then begin
      try
        Result := WaitForSingleObject(Handle, 180000) = 0;
      finally
        CloseHandle(Handle);
      end;
      if not Result then
        MsgBox('O Email ainda está aberto. Feche o programa e tente atualizar novamente.', mbError, MB_OK);
    end;
  end;
end;

{ Ao desinstalar, pergunta se quer apagar tambem as contas e configuracoes (o padrao e manter). }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Dados: String;
begin
  if CurUninstallStep = usPostUninstall then begin
    Dados := ExpandConstant('{userappdata}\SistemaEmail');
    if DirExists(Dados) then
      if MsgBox('Remover também as contas e configurações salvas do Email neste computador?' + #13#10 +
                '(Seus e-mails continuam no Gmail.)', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(Dados, True, True, True);
  end;
end;
