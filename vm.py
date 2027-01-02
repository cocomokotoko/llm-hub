"""Virtuele machines via QEMU (Windows, macOS en Linux).

De app bevat zelf geen virtualisatie; hij bedient de gratis QEMU die je
apart installeert:
  Windows: winget install SoftwareFreedomConservancy.QEMU
  macOS:   brew install qemu
  Linux:   sudo apt install qemu-system-x86 qemu-utils   (of jouw pakketbeheer)

Elke VM woont in ~/.llm_hub/vms/<naam>/ (vm.json, disk.qcow2, vm.pid).
Netwerk is alleen "user-mode NAT": de VM kan naar buiten, maar niets van
buiten kan erin. Versnelling: KVM (Linux), HVF (macOS), WHPX (Windows),
met val terug op software-emulatie (traag maar werkt overal).

De AI mag VM's maken, starten en (netjes) afsluiten; verwijderen kan alleen
door zelf de map van de VM te wissen.
"""

import json
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

VMS_DIR = Path.home() / ".llm_hub" / "vms"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")
AUTOSAVE_TAG = "autosave"
AUTOSAVE_MINUTES = 15
LIMITS = {"ram_mb": (256, 65536), "cpus": (1, 32), "disk_gb": (1, 1024)}
IS_WINDOWS = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"

INSTALL_HINT = ("QEMU is niet gevonden. Installeer het: Windows "
                "'winget install SoftwareFreedomConservancy.QEMU', macOS "
                "'brew install qemu', Linux 'sudo apt install qemu-system-x86 "
                "qemu-utils'. Start daarna LLM Hub opnieuw.")


class VmError(Exception):
    pass


# ---------------------------------------------------------------- QEMU zoeken

def host_arch() -> str:
    m = platform.machine().lower()
    return "aarch64" if m in ("arm64", "aarch64") else "x86_64"


def find_tool(naam: str):
    """Pad naar een QEMU-programma of None."""
    exe = naam + (".exe" if IS_WINDOWS else "")
    gevonden = shutil.which(exe)
    if gevonden:
        return gevonden
    kandidaten = []
    if IS_WINDOWS:
        for env in ("ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(env):
                kandidaten.append(Path(os.environ[env]) / "qemu" / exe)
    elif IS_MAC:
        kandidaten += [Path("/opt/homebrew/bin") / exe, Path("/usr/local/bin") / exe]
    for k in kandidaten:
        if k.is_file():
            return str(k)
    return None


def qemu_available() -> bool:
    return bool(find_tool(f"qemu-system-{host_arch()}") and find_tool("qemu-img"))


BYPASS_KEYS = ("BypassTPMCheck", "BypassSecureBootCheck", "BypassRAMCheck",
               "BypassStorageCheck", "BypassCPUCheck")


FIRST_LOGON_INSTALL = (
    "powershell -NoProfile -ExecutionPolicy Bypass -Command \"foreach($l in "
    "'D','E','F','G','H','I','J','K','L'){ $p=$l+':\\LLMHub-Setup.exe'; "
    "if(Test-Path $p){ Start-Process $p -ArgumentList '/S' -Wait; break } }\"")


def unattend_xml(bypass: bool = True, install_llmhub: bool = False) -> str:
    """autounattend.xml voor het virtuele USB-station.

    - bypass: zet de Windows 11-controles in Setup uit (LabConfig, alleen voor
      VM's; dezelfde methode die Microsoft noemt voor testmachines).
    - install_llmhub: installeert LLM Hub stil zodra je voor het eerst inlogt
      (FirstLogonCommands), vanaf hetzelfde virtuele station.
    """
    ns = ('xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State"')
    kop = ('<?xml version="1.0" encoding="utf-8"?>\n'
           '<unattend xmlns="urn:schemas-microsoft-com:unattend">')
    delen = []
    if bypass:
        cmds = "".join(
            f"<RunSynchronousCommand wcm:action=\"add\"><Order>{i}</Order>"
            f"<Path>reg add HKLM\\SYSTEM\\Setup\\LabConfig /v {k} /t REG_DWORD "
            f"/d 1 /f</Path></RunSynchronousCommand>"
            for i, k in enumerate(BYPASS_KEYS, 1))
        delen.append(
            '<settings pass="windowsPE">'
            '<component name="Microsoft-Windows-Setup" processorArchitecture="amd64" '
            f'publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS" {ns}>'
            f'<RunSynchronous>{cmds}</RunSynchronous></component></settings>')
    if install_llmhub:
        delen.append(
            '<settings pass="oobeSystem">'
            '<component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" '
            f'publicKeyToken="31bf3856ad364e35" language="neutral" versionScope="nonSxS" {ns}>'
            '<FirstLogonCommands><SynchronousCommand wcm:action="add"><Order>1</Order>'
            f'<CommandLine>{FIRST_LOGON_INSTALL.replace("&", "&amp;")}</CommandLine>'
            '<Description>LLM Hub installeren</Description>'
            '</SynchronousCommand></FirstLogonCommands></component></settings>')
    return kop + "".join(delen) + "</unattend>\n"


def _qpath(p) -> str:
    """Pad veilig in een QEMU-optie (een komma wordt ',,')."""
    return str(p).replace(",", ",,")


def _find_uefi_x86():
    """(code, vars-sjabloon) van edk2/OVMF voor x86-64, of None."""
    mappen = [Path("/usr/share/qemu"), Path("/usr/share/edk2/ovmf"),
              Path("/opt/homebrew/share/qemu"), Path("/usr/local/share/qemu")]
    if IS_WINDOWS:
        for env in ("ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(env):
                mappen.append(Path(os.environ[env]) / "qemu" / "share")
    for m in mappen:
        code, vars_ = m / "edk2-x86_64-code.fd", m / "edk2-i386-vars.fd"
        if code.is_file() and vars_.is_file():
            return str(code), str(vars_)
    for code, vars_ in (("/usr/share/OVMF/OVMF_CODE.fd", "/usr/share/OVMF/OVMF_VARS.fd"),
                        ("/usr/share/OVMF/OVMF_CODE_4M.fd", "/usr/share/OVMF/OVMF_VARS_4M.fd"),
                        ("/usr/share/edk2/x64/OVMF_CODE.4m.fd", "/usr/share/edk2/x64/OVMF_VARS.4m.fd")):
        if Path(code).is_file() and Path(vars_).is_file():
            return code, vars_
    return None


def _firmware_aarch64():
    for p in ("/opt/homebrew/share/qemu/edk2-aarch64-code.fd",
              "/usr/local/share/qemu/edk2-aarch64-code.fd",
              "/usr/share/qemu/edk2-aarch64-code.fd",
              "/usr/share/AAVMF/AAVMF_CODE.fd",
              "/usr/share/edk2/aarch64/QEMU_EFI-pflash.raw"):
        if Path(p).is_file():
            return p
    return None


# ---------------------------------------------------------------- configuratie

def validate(name, ram_mb, cpus, disk_gb):
    name = str(name).strip()
    if not NAME_RE.match(name):
        raise VmError("Naam: 1-32 tekens, alleen letters, cijfers, - en _ "
                      "(beginnend met een letter of cijfer).")
    waarden = {}
    for sleutel, w in (("ram_mb", ram_mb), ("cpus", cpus), ("disk_gb", disk_gb)):
        try:
            w = int(w)
        except (TypeError, ValueError):
            raise VmError(f"{sleutel} moet een geheel getal zijn.") from None
        lo, hi = LIMITS[sleutel]
        if not lo <= w <= hi:
            raise VmError(f"{sleutel} moet tussen {lo} en {hi} liggen.")
        waarden[sleutel] = w
    return name, waarden


def vm_dir(name: str) -> Path:
    if not NAME_RE.match(str(name)):
        raise VmError("Ongeldige VM-naam.")
    return VMS_DIR / name


def load(name: str) -> dict:
    p = vm_dir(name) / "vm.json"
    if not p.is_file():
        raise VmError(f"VM '{name}' bestaat niet.")
    return json.loads(p.read_text(encoding="utf-8"))


def _save(name: str, cfg: dict) -> None:
    (vm_dir(name) / "vm.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def list_vms() -> list:
    if not VMS_DIR.is_dir():
        return []
    return sorted(p.name for p in VMS_DIR.iterdir()
                  if (p / "vm.json").is_file() and NAME_RE.match(p.name))


def create(name, ram_mb=2048, cpus=2, disk_gb=20, iso_path="", windows11=False):
    name, w = validate(name, ram_mb, cpus, disk_gb)
    if windows11 and host_arch() != "x86_64":
        raise VmError("De Windows 11-modus is voor x86-64 computers.")
    d = VMS_DIR / name
    if d.exists():
        raise VmError(f"VM '{name}' bestaat al.")
    img = find_tool("qemu-img")
    if not img:
        raise VmError(INSTALL_HINT)
    iso = ""
    if iso_path:
        iso = str(Path(str(iso_path)).expanduser())
        if not Path(iso).is_file():
            raise VmError(f"ISO niet gevonden: {iso}")
    d.mkdir(parents=True)
    try:
        subprocess.run([img, "create", "-f", "qcow2", str(d / "disk.qcow2"),
                        f"{w['disk_gb']}G"], check=True, capture_output=True,
                       timeout=60, **_hidden())
    except Exception as exc:
        shutil.rmtree(d, ignore_errors=True)
        raise VmError(f"Schijf maken mislukt: {exc}") from None
    cfg = dict(w, name=name, iso=iso, arch=host_arch(), windows11=bool(windows11))
    _save(name, cfg)
    return cfg


def set_iso(name: str, iso_path: str) -> None:
    cfg = load(name)
    if iso_path and not Path(iso_path).expanduser().is_file():
        raise VmError(f"ISO niet gevonden: {iso_path}")
    cfg["iso"] = str(Path(iso_path).expanduser()) if iso_path else ""
    _save(name, cfg)


def guest_installer() -> Path:
    """LLMHub-Setup.exe van de nieuwste release (lokaal bewaard voor de VM)."""
    import updater
    tag, _assets = updater.latest_release()
    dest = VMS_DIR / "_cache" / f"LLMHub-Setup-{tag}.exe"
    if not dest.is_file():
        updater._download_to(updater._setup_url_for_tag(tag), dest)
    return dest


def _set_flag(name: str, sleutel: str, aan: bool) -> None:
    cfg = load(name)
    cfg[sleutel] = bool(aan)
    _save(name, cfg)


def set_fullscreen(name: str, aan: bool) -> None:
    _set_flag(name, "fullscreen", aan)


def set_autosave(name: str, aan: bool) -> None:
    _set_flag(name, "autosave", aan)


def set_mouse_capture(name: str, aan: bool) -> None:
    _set_flag(name, "mouse_capture", aan)


def set_install_llmhub(name: str, aan: bool) -> None:
    """LLM Hub automatisch in Windows installeren (zet de Windows 11-modus aan)."""
    if aan:
        set_windows11(name, True)
    _set_flag(name, "install_llmhub", aan)


def delete(name: str) -> str:
    """Verwijder een VM met schijf en instellingen. Een draaiende VM niet."""
    load(name)
    if is_running(name):
        raise VmError(f"'{name}' draait nog. Sluit hem eerst af of stop hem.")
    d = vm_dir(name).resolve()
    if d.parent != VMS_DIR.resolve() or not (d / "vm.json").is_file():
        raise VmError("Onverwacht pad; niets verwijderd.")
    shutil.rmtree(d)
    return f"VM '{name}' verwijderd (schijf en instellingen)."


def set_windows11(name: str, aan: bool) -> None:
    cfg = load(name)
    if aan and (cfg.get("arch") or host_arch()) != "x86_64":
        raise VmError("De Windows 11-modus is voor x86-64 computers.")
    cfg["windows11"] = bool(aan)
    if not aan:
        cfg["install_llmhub"] = False  # hangt van de Windows-modus af
    _save(name, cfg)


def build_command(cfg: dict, qemu: str, disk: Path, pidfile: Path, qmp_port: int,
                  plat: str = None, arch: str = None, firmware: str = None,
                  unattend_dir=None, uefi=None, gtk=False, loadvm=None):
    """De QEMU-opdracht voor een VM. Puur (geen bestanden/processen)."""
    plat = plat or sys.platform
    arch = arch or cfg.get("arch") or host_arch()
    hw = ("kvm" if plat.startswith("linux") else "hvf" if plat == "darwin" else
          "whpx" if plat.startswith("win") else None)
    # QEMU probeert de accelerators in volgorde: hardware eerst, dan software (tcg)
    accel = ["-accel", hw, "-accel", "tcg"] if hw else ["-accel", "tcg"]
    cmd = [qemu, "-name", cfg["name"], "-m", str(cfg["ram_mb"]),
           "-smp", str(cfg["cpus"]), *accel,
           "-pidfile", str(pidfile),
           *(["-drive", f"file={disk},format=qcow2,if=none,id=hd0",
              "-device", "ich9-ahci,id=ahci", "-device", "ide-hd,drive=hd0,bus=ahci.0",
              "-nic", "user,model=e1000e"]
             # Windows heeft geen virtio-stuurprogramma's: gebruik AHCI en Intel-netwerk
             if cfg.get("windows11") else
             ["-drive", f"file={disk},format=qcow2,if=virtio",
              "-nic", "user,model=virtio-net-pci"]),
           "-qmp", f"tcp:127.0.0.1:{qmp_port},server=on,wait=off"]
    if arch == "aarch64":
        if not firmware:
            raise VmError("Voor ARM is UEFI-firmware van QEMU nodig (edk2) en "
                          "die is niet gevonden.")
        # "host" kan alleen met hardware-versnelling op dezelfde architectuur
        cpu = "host" if hw in ("kvm", "hvf") and arch == host_arch() else "max"
        cmd += ["-machine", "virt", "-cpu", cpu, "-bios", firmware,
                "-device", "virtio-gpu-pci", "-device", "qemu-xhci",
                "-device", "usb-kbd", "-device", "usb-mouse"]
    else:
        cmd += ["-machine", "q35", "-cpu", "max",
                "-vga", "std" if cfg.get("windows11") else "virtio"]
    if cfg.get("fullscreen"):
        cmd += ["-full-screen"]
    capture = cfg.get("mouse_capture", True)
    if capture:
        # muis wordt bij aanwijzen vastgelegd in het VM-venster (vrijgeven: Ctrl+Alt+G)
        if gtk and not plat == "darwin":
            cmd += ["-display", "gtk,grab-on-hover=on"]
    else:
        # absolute aanwijzer: de muis loopt naadloos tussen pc en VM, zonder vastleggen
        cmd += ["-device", "qemu-xhci,id=xhci_tablet",
                "-device", "usb-tablet,bus=xhci_tablet.0"]
    if loadvm:
        cmd += ["-loadvm", loadvm]
    if cfg.get("windows11") and arch == "x86_64":
        if uefi:  # (code, vars-kopie van deze VM)
            cmd += ["-drive", f"if=pflash,format=raw,readonly=on,file={_qpath(uefi[0])}",
                    "-drive", f"if=pflash,format=qcow2,file={_qpath(uefi[1])}"]
        if unattend_dir:  # Setup vindt autounattend.xml op dit virtuele USB-station
            cmd += ["-drive", f"file=fat:ro:{_qpath(unattend_dir)},format=raw,"
                              "if=none,id=unatt,readonly=on",
                    "-device", "qemu-xhci", "-device", "usb-storage,drive=unatt,removable=on"]
    if cfg.get("iso"):
        cmd += ["-cdrom", cfg["iso"], "-boot", "order=dc"]
    return cmd


# ---------------------------------------------------------------- processen

def _pid(name: str):
    p = vm_dir(name) / "vm.pid"
    try:
        return int(p.read_text().strip())
    except (OSError, ValueError):
        return None


NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: geen zwart consolevenster op Windows


def _hidden() -> dict:
    """subprocess-opties die op Windows geen consolevenster openen."""
    return {"creationflags": NO_WINDOW} if IS_WINDOWS else {}


def _alive_windows(pid) -> bool:
    """Draait proces pid nog? Via de Windows-API, zonder extra programma."""
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    h = k32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    finally:
        k32.CloseHandle(ctypes.c_void_p(h))


def _alive(pid) -> bool:
    if not pid:
        return False
    if IS_WINDOWS:  # os.kill(pid, 0) zou hier het proces beeindigen
        return _alive_windows(pid)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def is_running(name: str) -> bool:
    return _alive(_pid(name))


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def host_ram_mb():
    """Geheugen van deze pc in MB, of None als dat niet te bepalen is."""
    try:
        if IS_WINDOWS:
            import ctypes

            class Mem(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong),
                            ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                            ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong),
                            ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong),
                            ("e", ctypes.c_ulonglong)]
            m = Mem()
            m.l = ctypes.sizeof(Mem)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return int(m.total // (1024 * 1024))
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
                   // (1024 * 1024))
    except Exception:
        return None


def ram_warning(name: str, ram_mb: int) -> str:
    """Waarschuwing als alle draaiende VM's samen te veel geheugen vragen."""
    totaal = host_ram_mb()
    if not totaal:
        return ""
    bezet = ram_mb
    for n in list_vms():
        if n != name and is_running(n):
            try:
                bezet += load(n)["ram_mb"]
            except Exception:
                pass
    if bezet > totaal * 0.75:
        return (f" LET OP: de draaiende VM's vragen samen {bezet} MB van de "
                f"{totaal} MB in deze pc; dat kan alles traag maken.")
    return ""


def _has_gtk(qemu: str) -> bool:
    try:
        uit = subprocess.run([qemu, "-display", "help"], capture_output=True,
                             text=True, timeout=10, **_hidden())
        return "gtk" in (uit.stdout + uit.stderr)
    except Exception:
        return False


def has_autosave(name: str) -> bool:
    img = find_tool("qemu-img")
    if not img:
        return False
    try:
        uit = subprocess.run([img, "snapshot", "-l", str(vm_dir(name) / "disk.qcow2")],
                             capture_output=True, text=True, timeout=30, **_hidden())
        return AUTOSAVE_TAG in uit.stdout.split()
    except Exception:
        return False


def _ensure_qcow2_vars(d: Path, template: str) -> Path:
    """UEFI-variabelen als qcow2, zodat snapshots (autosave) kunnen werken."""
    q = d / "uefi_vars.qcow2"
    if q.is_file():
        return q
    raw = d / "uefi_vars.fd"
    bron = raw if raw.is_file() else Path(template)  # bestaande VM: boot-items behouden
    img = find_tool("qemu-img")
    if not img:
        raise VmError(INSTALL_HINT)
    subprocess.run([img, "convert", "-f", "raw", "-O", "qcow2", str(bron), str(q)],
                   check=True, capture_output=True, timeout=60, **_hidden())
    return q


def _hmp(port: int, regel: str, timeout: float = 300) -> str:
    """Stuur een monitor-opdracht (bijv. savevm) en geef de uitvoer terug."""
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as s:
        f = s.makefile("rw", encoding="utf-8", newline="\n")
        f.readline()
        f.write(json.dumps({"execute": "qmp_capabilities"}) + "\n")
        f.flush()
        f.readline()
        f.write(json.dumps({"execute": "human-monitor-command",
                            "arguments": {"command-line": regel}}) + "\n")
        f.flush()
        antwoord = json.loads(f.readline() or "{}")
    if "error" in antwoord:
        return antwoord["error"].get("desc", "fout")
    return str(antwoord.get("return", "")).strip()


def _autosave_loop(name: str, port: int, minuten: int):
    fouten = 0
    while is_running(name) and fouten < 3:
        for _ in range(minuten * 60):
            if not is_running(name):
                return
            time.sleep(1)
        try:
            uit = _hmp(port, f"savevm {AUTOSAVE_TAG}")
        except Exception as exc:
            uit = str(exc)
        log = vm_dir(name) / "autosave.log"
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} "
                        f"{'OK' if not uit else uit}\n")
        except OSError:
            pass
        fouten = fouten + 1 if uit else 0


def start_autosave(name: str, port: int):
    import threading
    t = threading.Thread(target=_autosave_loop,
                         args=(name, port, AUTOSAVE_MINUTES), daemon=True)
    t.start()
    return t


def start(name: str, restore: bool = False) -> str:
    cfg = load(name)
    if is_running(name):
        return f"VM '{name}' draait al."
    qemu = find_tool(f"qemu-system-{cfg.get('arch') or host_arch()}")
    if not qemu:
        raise VmError(INSTALL_HINT)
    d = vm_dir(name)
    port = _free_port()
    unattend = uefi = None
    waarschuwing = ""
    if cfg.get("windows11"):
        unattend = d / "unattend"
        unattend.mkdir(exist_ok=True)
        (unattend / "autounattend.xml").write_text(
            unattend_xml(True, bool(cfg.get("install_llmhub"))), encoding="utf-8")
        doel = unattend / "LLMHub-Setup.exe"
        if cfg.get("install_llmhub"):
            try:
                bron = guest_installer()
                if not doel.is_file() or doel.stat().st_size != bron.stat().st_size:
                    shutil.copyfile(bron, doel)
            except Exception as exc:
                waarschuwing = (f" LET OP: de LLM Hub-installer kon niet worden "
                                f"opgehaald ({exc}); dan wordt hij niet automatisch "
                                "geinstalleerd.")
        elif doel.is_file():
            doel.unlink()
        gevonden = _find_uefi_x86()
        if gevonden:
            uefi = (gevonden[0], str(_ensure_qcow2_vars(d, gevonden[1])))
    loadvm = None
    if restore:
        if not has_autosave(name):
            raise VmError("Er is nog geen autosave voor deze VM.")
        loadvm = AUTOSAVE_TAG
    cmd = build_command(cfg, qemu, d / "disk.qcow2", d / "vm.pid", port,
                        firmware=_firmware_aarch64(), unattend_dir=unattend,
                        uefi=uefi, gtk=_has_gtk(qemu), loadvm=loadvm)
    (d / "qmp.port").write_text(str(port))
    kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
          "stdin": subprocess.DEVNULL}
    if IS_WINDOWS:
        # eigen procesgroep, en geen consolevenster (QEMU tekent zelf zijn venster)
        kw["creationflags"] = NO_WINDOW | 0x00000200
    else:
        kw["start_new_session"] = True
    proc = subprocess.Popen(cmd, **kw)
    for _ in range(30):  # wacht tot QEMU draait of meteen stopt
        time.sleep(0.2)
        if proc.poll() is not None:
            raise VmError("QEMU stopte direct na het starten. Controleer geheugen "
                          "en schijfruimte, of start QEMU met hetzelfde commando "
                          "in een terminal voor de foutmelding.")
        if _pid(name):
            break
    tip = ""
    if cfg.get("autosave", True):
        start_autosave(name, port)
        tip += (f" Autosave: elke {AUTOSAVE_MINUTES} minuten wordt de VM-toestand "
                "bewaard (de VM staat dan heel even stil).")
    if cfg.get("mouse_capture", True):
        tip += " De muis wordt vastgelegd in de VM; vrijgeven met Ctrl+Alt+G."
    tip += ram_warning(name, cfg["ram_mb"])
    if cfg.get("windows11"):
        tip = (" Windows 11-modus staat aan. Blokkeert Setup toch op TPM/Secure "
               "Boot: klik in het VM-scherm, druk Shift+F10 en typ de twee "
               "reg add-opdrachten uit de README, sluit met exit en klik "
               "Vorige en dan weer Volgende.")
    if cfg.get("fullscreen"):
        tip += " Volledig scherm: verlaten of terugkeren met Ctrl+Alt+F."
    if cfg.get("install_llmhub") and not waarschuwing:
        tip += (" LLM Hub wordt automatisch geinstalleerd bij de eerste keer "
                "inloggen in Windows.")
    return f"VM '{name}' gestart." + tip + waarschuwing


def _qmp(port: int, command: str) -> None:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        f = s.makefile("rw", encoding="utf-8", newline="\n")
        f.readline()  # begroeting
        for cmd in ("qmp_capabilities", command):
            f.write(json.dumps({"execute": cmd}) + "\n")
            f.flush()
            f.readline()


BYPASS_COMMANDS = [
    r"reg add HKLM\SYSTEM\Setup\LabConfig /v BypassTPMCheck /t REG_DWORD /d 1 /f",
    r"reg add HKLM\SYSTEM\Setup\LabConfig /v BypassSecureBootCheck /t REG_DWORD /d 1 /f",
    "exit",
]
_SPECIAL = {" ": "spc", "\\": "backslash", "/": "slash", "-": "minus", "_": "minus"}


def keys_for(tekst: str) -> list:
    """Toetsen (qcode-lijsten) om `tekst` te typen op een US-toetsenbord."""
    uit = []
    for ch in tekst:
        if ch.isalpha() and ch.isascii():
            uit.append((["shift", ch.lower()] if ch.isupper() else [ch]))
        elif ch.isdigit():
            uit.append([ch])
        elif ch == "_":
            uit.append(["shift", "minus"])
        elif ch in _SPECIAL:
            uit.append([_SPECIAL[ch]])
        else:
            raise VmError(f"Teken '{ch}' kan niet getypt worden.")
    return uit


def _qmp_keys(port: int, toetsen: list, pauze: float = 0.06) -> None:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        f = s.makefile("rw", encoding="utf-8", newline="\n")
        f.readline()
        f.write(json.dumps({"execute": "qmp_capabilities"}) + "\n")
        f.flush()
        f.readline()
        for keys in toetsen:
            if isinstance(keys, (int, float)):
                time.sleep(keys)
                continue
            opdracht = {"execute": "send-key", "arguments": {
                "keys": [{"type": "qcode", "data": k} for k in keys],
                "hold-time": 40}}
            f.write(json.dumps(opdracht) + "\n")
            f.flush()
            f.readline()
            time.sleep(pauze)


def bypass_windows11_now(name: str) -> str:
    """Typ de TPM/Secure Boot-bypass in de draaiende VM (Shift+F10 in Setup).

    Werkt als Windows Setup op het systeemcontrole-scherm staat en het
    toetsenbord op Verenigde Staten (US) staat.
    """
    load(name)
    if not is_running(name):
        raise VmError("Start de VM eerst en wacht tot Windows Setup de "
                      "melding over de systeemvereisten toont.")
    port = int((vm_dir(name) / "qmp.port").read_text())
    reeks = [["shift", "f10"], 2.5]
    for cmd in BYPASS_COMMANDS:
        reeks += keys_for(cmd) + [["ret"], 1.2]
    _qmp_keys(port, reeks)
    return ("Opdrachten getypt in de VM. Klik in Windows Setup op Vorige en "
            "daarna op Volgende.")


def stop(name: str, force: bool = False) -> str:
    load(name)
    pid = _pid(name)
    if not _alive(pid):
        return f"VM '{name}' draait niet."
    if force:
        os.kill(pid, signal.SIGTERM)
        return f"VM '{name}' geforceerd gestopt (alsof de stekker eruit ging)."
    try:
        port = int((vm_dir(name) / "qmp.port").read_text())
        _qmp(port, "system_powerdown")
    except Exception as exc:
        raise VmError(f"Netjes afsluiten lukte niet ({exc}). Sluit af in de VM "
                      "zelf of stop geforceerd.") from None
    return (f"Afsluitsignaal gestuurd naar '{name}'. Het gastsysteem sluit zelf "
            "af; dat kan even duren.")


def status(name: str) -> str:
    cfg = load(name)
    return (f"{name}: {'draait' if is_running(name) else 'gestopt'}, "
            f"{cfg['ram_mb']} MB RAM, {cfg['cpus']} cpu, {cfg['disk_gb']} GB schijf"
            + (f", ISO: {Path(cfg['iso']).name}" if cfg.get("iso") else "")
            + (", Windows 11-modus" if cfg.get("windows11") else "")
            + (", volledig scherm" if cfg.get("fullscreen") else "")
            + (", installeert LLM Hub" if cfg.get("install_llmhub") else "")
            + (", autosave" if cfg.get("autosave", True) else "")
            + (", muis vastgelegd" if cfg.get("mouse_capture", True) else ""))


# ---------------------------------------------------------------- AI-tools

def _veilig(fn):
    def wrapped(*a, **kw):
        try:
            return fn(*a, **kw)
        except VmError as exc:
            return f"FOUT: {exc}"
        except Exception as exc:
            return f"FOUT: {exc}"
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


@_veilig
def vm_list() -> str:
    """Alle virtuele machines met hun status."""
    namen = list_vms()
    tekst = "\n".join(status(n) for n in namen) or "(nog geen virtuele machines)"
    if not qemu_available():
        tekst += "\n" + INSTALL_HINT
    return tekst


@_veilig
def vm_status(name: str) -> str:
    """Status van een VM."""
    return status(str(name))


@_veilig
def vm_create(name: str, ram_mb: int = 2048, cpus: int = 2, disk_gb: int = 20,
              iso_path: str = "", windows11: bool = False) -> str:
    """Maak een nieuwe VM (lege schijf, optioneel ISO; windows11=true voor Windows 11)."""
    cfg = create(name, ram_mb, cpus, disk_gb, iso_path, windows11)
    return f"VM '{cfg['name']}' gemaakt. Start hem met vm_start."


@_veilig
def vm_start(name: str) -> str:
    """Start een VM (opent een QEMU-venster)."""
    return start(str(name))


@_veilig
def vm_stop(name: str) -> str:
    """Sluit een VM netjes af (stuurt een afsluitsignaal)."""
    return stop(str(name))


TOOLS = {f.__name__: f for f in (vm_list, vm_status, vm_create, vm_start, vm_stop)}
