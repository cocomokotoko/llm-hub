"""Maakt version_info.txt voor PyInstaller: bestandseigenschappen van LLMHub.exe
(uitgever, productnaam, versie). Draait alleen in de build (Windows)."""

import sys

import version

BEDRIJF = "cocomokotoko"


def tekst(versie: str = None) -> str:
    v = versie or version.APP_VERSION
    delen = [int(x) for x in v.split(".")[:3]]
    delen += [0] * (4 - len(delen))
    tup = ", ".join(str(x) for x in delen)
    vier = ".".join(str(x) for x in delen)
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({tup}), prodvers=({tup}), mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', '{BEDRIJF}'),
      StringStruct('FileDescription', 'LLM Hub'),
      StringStruct('FileVersion', '{vier}'),
      StringStruct('InternalName', 'LLMHub'),
      StringStruct('LegalCopyright', '{BEDRIJF}'),
      StringStruct('OriginalFilename', 'LLMHub.exe'),
      StringStruct('ProductName', 'LLM Hub'),
      StringStruct('ProductVersion', '{vier}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


if __name__ == "__main__":
    open(sys.argv[1] if len(sys.argv) > 1 else "version_info.txt", "w",
         encoding="utf-8").write(tekst())
