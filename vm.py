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


def create(name, ram_mb=2048, cpus=2, disk_gb=20, iso_path=""):
    name, w = validate(name, ram_mb, cpus, disk_gb)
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
                       timeout=60)
    except Exception as exc:
        shutil.rmtree(d, ignore_errors=True)
        raise VmError(f"Schijf maken mislukt: {exc}") from None
    cfg = dict(w, name=name, iso=iso, arch=host_arch())
    _save(name, cfg)
    return cfg


def set_iso(name: str, iso_path: str) -> None:
    cfg = load(name)
    if iso_path and not Path(iso_path).expanduser().is_file():
        raise VmError(f"ISO niet gevonden: {iso_path}")
    cfg["iso"] = str(Path(iso_path).expanduser()) if iso_path else ""
    _save(name, cfg)


def build_command(cfg: dict, qemu: str, disk: Path, pidfile: Path, qmp_port: int,
                  plat: str = None, arch: str = None, firmware: str = None):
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
           "-drive", f"file={disk},format=qcow2,if=virtio",
           "-nic", "user,model=virtio-net-pci",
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
        cmd += ["-machine", "q35", "-cpu", "max", "-vga", "virtio"]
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


def _alive(pid) -> bool:
    if not pid:
        return False
    if IS_WINDOWS:  # os.kill(pid, 0) zou hier het proces beeindigen
        try:
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                                 capture_output=True, text=True, timeout=10).stdout
            return str(pid) in out
        except Exception:
            return False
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


def start(name: str) -> str:
    cfg = load(name)
    if is_running(name):
        return f"VM '{name}' draait al."
    qemu = find_tool(f"qemu-system-{cfg.get('arch') or host_arch()}")
    if not qemu:
        raise VmError(INSTALL_HINT)
    d = vm_dir(name)
    port = _free_port()
    cmd = build_command(cfg, qemu, d / "disk.qcow2", d / "vm.pid", port,
                        firmware=_firmware_aarch64())
    (d / "qmp.port").write_text(str(port))
    kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
          "stdin": subprocess.DEVNULL}
    if IS_WINDOWS:
        kw["creationflags"] = 0x00000008 | 0x00000200  # DETACHED | NEW_GROUP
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
    return f"VM '{name}' gestart."


def _qmp(port: int, command: str) -> None:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        f = s.makefile("rw", encoding="utf-8", newline="\n")
        f.readline()  # begroeting
        for cmd in ("qmp_capabilities", command):
            f.write(json.dumps({"execute": cmd}) + "\n")
            f.flush()
            f.readline()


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
            + (f", ISO: {Path(cfg['iso']).name}" if cfg.get("iso") else ""))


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
              iso_path: str = "") -> str:
    """Maak een nieuwe VM (lege schijf, optioneel met installatie-ISO)."""
    cfg = create(name, ram_mb, cpus, disk_gb, iso_path)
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
