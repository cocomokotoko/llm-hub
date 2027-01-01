; LLM Hub installer - nieuwste versie - Windows .exe met auto-update.

; Installeert LLM Hub in Program Files met startmenu- en
; bureaublad-snelkoppeling, en registreert een verwijderprogramma
; (uninstall.exe) dat ook via de app zelf is te starten.
; De exe bevat de universele engine (AVX, zonder AVX2): werkt op
; elke CPU sinds 2011, dus er is geen aparte Compat-versie meer.

!ifndef VERSION
  !define VERSION "0.0.0"
!endif

; Bestandseigenschappen van de installer (Uitgever/Bedrijf: cocomokotoko)
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "LLM Hub"
VIAddVersionKey "CompanyName" "cocomokotoko"
VIAddVersionKey "LegalCopyright" "cocomokotoko"
VIAddVersionKey "FileDescription" "LLM Hub installer"
VIAddVersionKey "FileVersion" "${VERSION}.0"
VIAddVersionKey "ProductVersion" "${VERSION}.0"

Name "LLM Hub"
OutFile "dist\LLMHub-Setup.exe"
InstallDir "$PROGRAMFILES64\LLMHub"
RequestExecutionLevel admin
Page directory
Page instfiles

Section "Installeren"
  SetOutPath $INSTDIR
  File "dist\LLMHub.exe"
  ; Startmenu
  CreateDirectory "$SMPROGRAMS\LLM Hub"
  CreateShortcut "$SMPROGRAMS\LLM Hub\LLM Hub.lnk" "$INSTDIR\LLMHub.exe"
  ; Bureaublad
  CreateShortcut "$DESKTOP\LLM Hub.lnk" "$INSTDIR\LLMHub.exe"
  ; Verwijderen + schone registratie in Windows
  WriteUninstaller "$INSTDIR\uninstall.exe"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LLMHub" "DisplayName" "LLM Hub"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LLMHub" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LLMHub" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LLMHub" "Publisher" "cocomokotoko"
SectionEnd

Section "Uninstall"
  Delete "$INSTDIR\LLMHub.exe"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\LLM Hub\LLM Hub.lnk"
  RMDir "$SMPROGRAMS\LLM Hub"
  Delete "$DESKTOP\LLM Hub.lnk"
  DeleteRegKey HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LLMHub"
SectionEnd
