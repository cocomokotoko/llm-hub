";" LLM Hub installer - nieuwste versie - Windows .exe met auto-update.

; Installeert LLM Hub in Program Files met startmenu- en
; bureaublad-snelkoppeling, en registreert een verwijderprogramma
; (uninstall.exe) dat ook via de app zelf is te starten.
; Bevat bewust de COMPATIBele engine (zonder AVX), zodat de app
; op elke CPU start, ook oudere processors.

Name "LLM Hub"
OutFile "dist\\LLMHub-Setup.exe"
InstallDir "$PROGRAMFILES64\\LLMHub"
RequestExecutionLevel admin
Page directory
Page instfiles

Section "Installeren"
  SetOutPath $INSTDIR
  ; De compatible exe komt als LLMHub.exe in de installatiemap
  File "/oname=LLMHub.exe" "dist\\LLMHub-Compat.exe"
  ; Startmenu
  CreateDirectory "$SMPROGRAMS\\LLM Hub"
  CreateShortcut "$SMPROGRAMS\\LLM Hub\\LLM Hub.lnk" "$INSTDIR\\LLMHub.exe"
  ; Bureaublad
  CreateShortcut "$DESKTOP\\LLM Hub.lnk" "$INSTDIR\\LLMHub.exe"
  ; Verwijderen + schone registratie in Windows
  WriteUninstaller "$INSTDIR\\uninstall.exe"
  WriteRegStr HKLM "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\LLMHub" "DisplayName" "LLM Hub"
  WriteRegStr HKLM "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\LLMHub" "DisplayVersion" "1.4.6"
  WriteRegStr HKLM "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\LLMHub" "UninstallString" '"$INSTDIR\\uninstall.exe"'
  WriteRegStr HKLM "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\LLMHub" "Publisher" "cocomokotoko"
SectionEnd

Section "Uninstall"
  Delete "$INSTDIR\\LLMHub.exe"
  Delete "$INSTDIR\\uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\\LLM Hub\\LLM Hub.lnk"
  RMDir "$SMPROGRAMS\\LLM Hub"
  Delete "$DESKTOP\\LLM Hub.lnk"
  DeleteRegKey HKLM "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\LLMHub"
SectionEnd
