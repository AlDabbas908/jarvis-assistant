; Jarvis-Setup.exe, made by installer/build.py. It installs for this user only, in %LOCALAPPDATA%\Jarvis, and never asks for an administrator.
; Python comes from Astral, packages from PyPI: exactly the versions in installer\windows.txt, each checked against its hash.
; Silent, for the test on GitHub: Jarvis-Setup.exe /S, and Uninstall.exe /S (/FORGET deletes notes and vaults too).
Unicode true
!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!include "nsDialogs.nsh"

Name "Jarvis"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Jarvis"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "Jarvis ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Jarvis"
VIAddVersionKey "FileDescription" "Installs Jarvis"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" ""
!define ENTRY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Jarvis"
!define PYTHON "$INSTDIR\.venv\Scripts\python.exe"
!define LOG "$INSTDIR\install.log"

!ifdef ICON
  !define MUI_ICON "${ICON}"
  !define MUI_UNICON "${ICON}"
!endif
!define MUI_WELCOMEFINISHPAGE_BITMAP "${ART}"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Install Jarvis"
!define MUI_WELCOMEPAGE_TEXT "Jarvis is a voice assistant for your computer. You need your own ChatGPT or Claude account, which he asks for once he is installed.$\r$\n$\r$\nThis downloads about 250 MB and takes some minutes, and his voice and hearing (600 MB) follow while he shows you round. He goes into a folder of his own, needs no administrator, and can be removed again in Windows' settings."
!insertmacro MUI_PAGE_WELCOME
Page custom CardPage CardLeave
!define MUI_PAGE_CUSTOMFUNCTION_SHOW OwnBar
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "Jarvis is installed"
!define MUI_FINISHPAGE_TEXT "He opens in a window of his own and shows you round: your name, your accounts, and whether you can hear each other."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Start Jarvis"
!define MUI_FINISHPAGE_RUN_FUNCTION Start
!insertmacro MUI_PAGE_FINISH
UninstPage custom un.KeepPage un.KeepLeave
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Var Card      ; 1 = use the NVIDIA card
Var CardBox
Var Lock
Var Code
Var Keep
Var Tools
Var KeepBox
Var ToolsBox
Var Bar      ; the bar on the page that installs, 0 to 1000
Var At       ; where it is

; Run something out of sight, with what it says in install.log. $Code is how it ended.
!macro Quietly COMMAND
  nsExec::Exec `"$SYSDIR\cmd.exe" /d /c "${COMMAND} >> "${LOG}" 2>&1"`
  Pop $Code
!macroend
!macro Step SAYS COMMAND
  DetailPrint "${SAYS}"
  !insertmacro Quietly `${COMMAND}`
  ${If} $Code != 0
    StrCpy $1 "${SAYS}"
    Call Failed
  ${EndIf}
!macroend
; The same for a step that takes long. Meanwhile the bar goes from where it is to TO (of 1000), by how much of its MB are on the disk. That is told from
; the space left, as adding up thousands of files takes a script longer than the files themselves.
!macro Watched SAYS COMMAND MB TO
  DetailPrint "${SAYS}"
  SetDetailsPrint none
  Delete "$INSTDIR\.python\done"
  ; From a file, and with no whole path in it: a name with letters of another alphabet would not survive there.
  FileOpen $0 "$INSTDIR\.python\step.cmd" w
  FileWrite $0 "@echo off$\r$\n${COMMAND} >> install.log 2>&1$\r$\nif errorlevel 1 (>.python\done echo 1) else (>.python\done echo 0)$\r$\n"
  FileClose $0
  ExecShell "" "$SYSDIR\cmd.exe" "/d /c .python\step.cmd" SW_HIDE
  SetDetailsPrint both
  StrCpy $R0 "${SAYS}"
  StrCpy $R2 ${MB}
  StrCpy $R3 ${TO}
  Call Watch
!macroend
!macro Bar TO
  StrCpy $At ${TO}
  Call MoveBar
!macroend
!macro Env NAME VALUE
  System::Call 'kernel32::SetEnvironmentVariable(t "${NAME}", t "${VALUE}")'
!macroend

; NSIS moves its own bar by how many lines of this script are behind it, which stands still for the minutes that matter. So this one is in its place.
Function OwnBar
  FindWindow $0 "#32770" "" $HWNDPARENT
  GetDlgItem $1 $0 1004
  ShowWindow $1 ${SW_HIDE}
  System::Call '*(i, i, i, i) p .r2'
  System::Call 'user32::GetWindowRect(p r1, p r2)'
  System::Call 'user32::MapWindowPoints(p 0, p r0, p r2, i 2)'
  System::Call '*$2(i .r3, i .r4, i .r5, i .r6)'
  System::Free $2
  IntOp $5 $5 - $3
  IntOp $6 $6 - $4
  System::Call 'user32::CreateWindowEx(i 0, t "msctls_progress32", t "", i ${WS_CHILD}|${WS_VISIBLE}, i r3, i r4, i r5, i r6, p r0, p 0, p 0, p 0) p .s'
  Pop $Bar
  SendMessage $Bar ${PBM_SETRANGE32} 0 1000
FunctionEnd
Function MoveBar
  SendMessage $Bar ${PBM_SETPOS} $At 0
FunctionEnd

Function Watch
  StrCpy $R4 $At   ; where the bar was
  StrCpy $R5 0     ; seconds
  ${GetRoot} "$INSTDIR" $R1
  ${DriveSpace} "$R1\" "/D=F /S=M" $R6
  StrCpy $R7 0     ; percent
  ${Do}
    Sleep 1000
    IntOp $R5 $R5 + 1
    ${If} ${FileExists} "$INSTDIR\.python\done"
      ClearErrors
      FileOpen $0 "$INSTDIR\.python\done" r
      FileReadByte $0 $Code
      FileClose $0
      ${IfNot} ${Errors}
        IntOp $Code $Code - 48  ; "0" or "1"
        ${ExitDo}
      ${EndIf}
    ${EndIf}
    ${If} $R5 > 5400
      StrCpy $Code 1
      ${ExitDo}
    ${EndIf}
    ${DriveSpace} "$R1\" "/D=F /S=M" $0
    IntOp $0 $R6 - $0
    IntOp $0 $0 * 100
    IntOp $0 $0 / $R2
    ${If} $0 > 99
      StrCpy $0 99
    ${EndIf}
    ${If} $0 < $R7  ; something else was cleared away
      StrCpy $0 $R7
    ${EndIf}
    StrCpy $R7 $0
    IntOp $1 $R3 - $R4
    IntOp $1 $1 * $0
    IntOp $1 $1 / 100
    IntOp $At $R4 + $1
    Call MoveBar
    SetDetailsPrint textonly
    DetailPrint "$R0: $0%"
    SetDetailsPrint both
  ${Loop}
  SetDetailsPrint none
  Delete "$INSTDIR\.python\done"
  Delete "$INSTDIR\.python\step.cmd"
  SetDetailsPrint both
  StrCpy $At $R3
  Call MoveBar
  ${If} $Code != 0
    StrCpy $1 $R0
    Call Failed
  ${EndIf}
FunctionEnd

Function Failed
  SetErrorLevel 2
  MessageBox MB_OK|MB_ICONEXCLAMATION "This step didn't work: $1$\r$\n$\r$\nCheck that you're online and have 5 GB free, then run the installer again. It carries on from here.$\r$\n$\r$\nWhat went wrong is in ${LOG}." /SD IDOK
  Abort "Not installed yet. Run the installer again to carry on."
FunctionEnd

; $0 = 1 while he is running: Windows keeps a running program's file from being written to. pythonw is what starts him and says why he stopped,
; and python is there as long as he is, and after a goodbye as long as the window with his power button.
!macro IsRunning file
  ${If} ${FileExists} "${file}"
    ClearErrors
    FileOpen $1 "${file}" a
    ${If} ${Errors}
      StrCpy $0 1
    ${Else}
      FileClose $1
    ${EndIf}
  ${EndIf}
!macroend
!macro Running UN
Function ${UN}Running
  StrCpy $0 0
  !insertmacro IsRunning "${PYTHON}"
  !insertmacro IsRunning "$INSTDIR\.venv\Scripts\pythonw.exe"
FunctionEnd
Function ${UN}WaitUntilClosed
  again:
  Call ${UN}Running
  ${If} $0 = 1
    SetErrorLevel 3
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "Jarvis is running. Say or type goodbye to him and close his window, then choose Retry. If you can't see him, open him from his icon first." /SD IDCANCEL IDRETRY again
    Quit
  ${EndIf}
FunctionEnd
!macroend
!insertmacro Running ""
!insertmacro Running "un."

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_OK|MB_ICONSTOP "Jarvis needs 64-bit Windows 10 or 11." /SD IDOK
    Quit
  ${EndIf}
  ${If} ${FileExists} "$INSTDIR\.git\*.*"
    MessageBox MB_OK|MB_ICONSTOP "$INSTDIR already has a Jarvis that was downloaded with Git. Move or rename that folder first." /SD IDOK
    Quit
  ${EndIf}
  ; Not over a folder with something else in it.
  ${If} ${FileExists} "$INSTDIR\*.*"
  ${AndIfNot} ${FileExists} "$INSTDIR\release.json"
  ${AndIfNot} ${FileExists} "${LOG}"
    MessageBox MB_OK|MB_ICONSTOP "There is already a folder called $INSTDIR, and it isn't mine. Move or rename it first." /SD IDOK
    Quit
  ${EndIf}
  StrCpy $Card 0
  ${If} ${FileExists} "$INSTDIR\.venv\Lib\site-packages\onnxruntime_gpu-*.*"
    StrCpy $Card 1
  ${EndIf}
FunctionEnd

; $0 = 1 with an NVIDIA card whose driver is there.
Function HasCard
  StrCpy $0 0
  ${DisableX64FSRedirection}
  ${If} ${FileExists} "$WINDIR\System32\nvidia-smi.exe"
    StrCpy $0 1
  ${EndIf}
  ${EnableX64FSRedirection}
FunctionEnd

Function CardPage
  Call HasCard
  ${If} $0 = 0
  ${OrIf} ${FileExists} "$INSTDIR\release.json"
    Abort  ; nothing to ask
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "Your graphics card" "Jarvis can use it to hear and speak faster."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 36u "You have an NVIDIA graphics card. With it Jarvis answers sooner and sounds a little better, and he leaves it alone while you play a game. It takes 2 GB more to download, and works best on an RTX card."
  Pop $0
  ${NSD_CreateCheckbox} 0 46u 100% 12u "Use my graphics card (2 GB more)"
  Pop $CardBox
  nsDialogs::Show
FunctionEnd
Function CardLeave
  ${NSD_GetState} $CardBox $Card
FunctionEnd

Section "Jarvis"
  AddSize 1900000
  SetDetailsView show
  Call WaitUntilClosed
  SetOutPath "$INSTDIR"
  FileOpen $0 "${LOG}" w
  FileWrite $0 "Jarvis ${VERSION}$\r$\n"
  FileClose $0
  !insertmacro Env "PYTHONUTF8" "1"
  !insertmacro Env "PYTHONHOME" ""
  !insertmacro Env "PYTHONPATH" ""
  !insertmacro Env "UV_NO_CONFIG" "1"
  !insertmacro Env "UV_NO_PROGRESS" "1"
  !insertmacro Env "UV_CACHE_DIR" "$INSTDIR\.python\cache"
  !insertmacro Env "UV_PYTHON_INSTALL_DIR" "$INSTDIR\.python"
  !insertmacro Env "UV_PYTHON_INSTALL_BIN" "0"
  !insertmacro Env "UV_PYTHON_INSTALL_REGISTRY" "0"
  !insertmacro Env "UV_PYTHON_PREFERENCE" "only-managed"

  ; A version that is here already: his settings are kept, and what the new one no longer has is cleared away at the end.
  ${If} ${FileExists} "$INSTDIR\release.json"
  ${AndIf} ${FileExists} "${PYTHON}"
    !insertmacro Step "Keeping your settings" `"${PYTHON}" -m jarvis.release keep-edits`
  ${EndIf}

  DetailPrint "Copying Jarvis"
  SetDetailsPrint none
  File /r "${APP}\*.*"
  SetOutPath "$INSTDIR\.python"
  File "${UV}"
  SetOutPath "$INSTDIR"
  SetDetailsPrint both
  !insertmacro Bar 40
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  Call Register  ; from here on it can be removed, however far it gets

  !insertmacro Watched "Getting Python (1 of 3)" `.python\uv.exe python install 3.12` 80 130
  ${IfNot} ${FileExists} "${PYTHON}"
    !insertmacro Step "Making room for it (1 of 3)" `".python\uv.exe" venv --seed --python 3.12 .venv`
  ${EndIf}
  StrCpy $Lock "installer\windows.txt"
  StrCpy $3 560    ; MB, unpacked
  ${If} $Card = 1
    StrCpy $Lock "installer\windows-nvidia.txt"
    StrCpy $3 3270
    !insertmacro Quietly `".python\uv.exe" pip uninstall --python "${PYTHON}" onnxruntime`  ; the two get in each other's way
  ${EndIf}
  ; Without looking at what each needs: the list is whole, and with a graphics card onnxruntime is there under another name.
  !insertmacro Watched "Getting what he is made of (2 of 3)" `.python\uv.exe pip install --python .venv\Scripts\python.exe --no-deps --require-hashes --only-binary :all: -r $Lock` $3 850
  !insertmacro Step "Finishing (3 of 3)" `"${PYTHON}" -m jarvis.release finish`
  !insertmacro Bar 900
  !insertmacro Step "Trying him out (3 of 3)" `"${PYTHON}" -m jarvis --check`
  RMDir /r "$INSTDIR\.python\cache"

  ${If} ${FileExists} "$INSTDIR\jarvis\app_icon.py"
    !insertmacro Quietly `"${PYTHON}" -m jarvis.app_icon`
  ${Else}
    StrCpy $Code 1
  ${EndIf}
  ${If} $Code != 0
    CreateShortcut "$SMPROGRAMS\Jarvis.lnk" "$INSTDIR\run_jarvis.bat" "" "" 0 SW_SHOWMINIMIZED "" "Jarvis"
    CreateShortcut "$DESKTOP\Jarvis.lnk" "$INSTDIR\run_jarvis.bat" "" "" 0 SW_SHOWMINIMIZED "" "Jarvis"
  ${EndIf}
  Call Register  ; again, now that his size is known
  !insertmacro Bar 1000
  DetailPrint "Jarvis is installed."
SectionEnd

Function Register
  WriteRegStr HKCU "${ENTRY}" "DisplayName" "Jarvis"
  WriteRegStr HKCU "${ENTRY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${ENTRY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${ENTRY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${ENTRY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegStr HKCU "${ENTRY}" "URLInfoAbout" "https://github.com/${REPOSITORY}"
  WriteRegDWORD HKCU "${ENTRY}" "NoModify" 1
  WriteRegDWORD HKCU "${ENTRY}" "NoRepair" 1
  ${If} ${FileExists} "$INSTDIR\jarvis\hud\static\icon\jarvis.ico"
    WriteRegStr HKCU "${ENTRY}" "DisplayIcon" "$INSTDIR\jarvis\hud\static\icon\jarvis.ico"
  ${EndIf}
  SetDetailsPrint none
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  SetDetailsPrint both
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKCU "${ENTRY}" "EstimatedSize" "$0"
FunctionEnd

Function Start
  SetOutPath "$INSTDIR"
  ${If} ${FileExists} "$SMPROGRAMS\Jarvis.lnk"
    ExecShell "open" "$SMPROGRAMS\Jarvis.lnk"
  ${Else}
    ExecShell "open" "$INSTDIR\run_jarvis.bat" "" SW_SHOWMINIMIZED
  ${EndIf}
FunctionEnd

; ---------- taking him off again ----------
Function un.onInit
  ${IfNot} ${FileExists} "$INSTDIR\release.json"  ; the only folder this may ever delete is his
    MessageBox MB_OK|MB_ICONSTOP "Jarvis isn't in $INSTDIR, so nothing has been removed." /SD IDOK
    Quit
  ${EndIf}
  StrCpy $Keep 1
  StrCpy $Tools 0
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/FORGET" $1
  ${IfNot} ${Errors}
    StrCpy $Keep 0
  ${EndIf}
FunctionEnd

Function un.KeepPage
  !insertmacro MUI_HEADER_TEXT "Remove Jarvis" "His folder, his settings and his sign-ins to your other apps go."
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateCheckbox} 0 0 100% 12u "Keep my vaults, notes and routines"
  Pop $KeepBox
  ${NSD_Check} $KeepBox
  ${NSD_CreateLabel} 12u 14u 95% 20u "They move to a folder called From Jarvis in your Documents, with anything he made for you. Without this they are deleted."
  Pop $0
  ${NSD_CreateCheckbox} 0 44u 100% 12u "Also remove Codex and Claude Code"
  Pop $ToolsBox
  ${NSD_CreateLabel} 12u 58u 95% 28u "He reaches ChatGPT and Claude through these. Only what his setup installed is removed, with its sign-in. Leave this if you use them yourself."
  Pop $0
  nsDialogs::Show
FunctionEnd
Function un.KeepLeave
  ${NSD_GetState} $KeepBox $Keep
  ${NSD_GetState} $ToolsBox $Tools
FunctionEnd

Section "Uninstall"
  Call un.WaitUntilClosed
  SetOutPath "$INSTDIR"
  StrCpy $2 ""
  ${If} $Keep = 1
    StrCpy $2 "$2 --keep"
  ${EndIf}
  ${If} $Tools = 1
    StrCpy $2 "$2 --tools"
  ${EndIf}
  !insertmacro Env "PYTHONUTF8" "1"
  DetailPrint "Putting what is yours in your Documents"
  !insertmacro Quietly `"${PYTHON}" -m jarvis.removal$2`
  ${If} $Code != 0
  ${AndIf} $Keep = 1
    ; It may only be that he was never fully installed. With nothing of the user's there, that doesn't matter.
    ${If} ${FileExists} "$INSTDIR\vaults\*.*"
    ${OrIf} ${FileExists} "$INSTDIR\workspace\*.*"
    ${OrIf} ${FileExists} "$INSTDIR\notes.md"
    ${OrIf} ${FileExists} "$INSTDIR\contacts.md"
    ${OrIf} ${FileExists} "$INSTDIR\pipelines.json"
    ${OrIf} ${FileExists} "$INSTDIR\settings.yaml"
      SetErrorLevel 2
      MessageBox MB_OK|MB_ICONEXCLAMATION "Your notes couldn't be moved to your Documents, so nothing has been removed. Copy what you want to keep from $INSTDIR, then remove Jarvis without keeping them." /SD IDOK
      Abort
    ${EndIf}
  ${EndIf}
  SetOutPath "$TEMP"  ; a folder in use can't be deleted
  DetailPrint "Removing Jarvis"
  SetDetailsPrint none
  Delete "$SMPROGRAMS\Jarvis.lnk"
  Delete "$DESKTOP\Jarvis.lnk"
  RMDir /r "$INSTDIR"
  SetDetailsPrint both
  DeleteRegKey HKCU "${ENTRY}"
  ${If} ${FileExists} "$INSTDIR\*.*"
    MessageBox MB_OK|MB_ICONINFORMATION "Jarvis is gone, but some files in $INSTDIR were in use. You can delete that folder after a restart." /SD IDOK
  ${EndIf}
SectionEnd
