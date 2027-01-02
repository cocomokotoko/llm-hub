"""Tests voor de QEMU-beheerlaag (zonder QEMU te starten)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import vm  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(vm, "VMS_DIR", Path(tmp.name) / "vms")
        p.start()
        self.addCleanup(p.stop)
        self.tmp = Path(tmp.name)

    def fake_create(self, name="demo", **kw):
        def run(cmd, **k):
            Path(cmd[4]).write_bytes(b"qcow")
            return mock.Mock(returncode=0)
        with mock.patch.object(vm, "find_tool", return_value="/usr/bin/qemu-img"), \
                mock.patch.object(vm.subprocess, "run", run):
            return vm.create(name, **kw)


class ValidationTests(unittest.TestCase):
    def test_names_and_limits(self):
        self.assertEqual(vm.validate("a-1_b", 2048, 2, 20)[0], "a-1_b")
        for bad in ("", "../x", "a b", "-x", "a" * 40, "x/y", "x\\y"):
            with self.assertRaises(vm.VmError, msg=bad):
                vm.validate(bad, 2048, 2, 20)
        for args in ((100, 2, 20), (2048, 0, 20), (2048, 2, 5000), ("x", 2, 20)):
            with self.assertRaises(vm.VmError):
                vm.validate("ok", *args)

    def test_vm_dir_blocks_path_tricks(self):
        with self.assertRaises(vm.VmError):
            vm.vm_dir("../../etc")


class CommandTests(unittest.TestCase):
    cfg = {"name": "d", "ram_mb": 1024, "cpus": 2, "disk_gb": 10, "iso": ""}

    def cmd(self, plat, **kw):
        return vm.build_command(dict(self.cfg, **kw.pop("cfg", {})), "qemu",
                                Path("disk.qcow2"), Path("vm.pid"), 4444,
                                plat=plat, **kw)

    def test_accelerator_per_os(self):
        for plat, hw in (("linux", "kvm"), ("darwin", "hvf"), ("win32", "whpx")):
            c = self.cmd(plat, arch="x86_64")
            i = c.index("-accel")
            self.assertEqual(c[i + 1], hw)
            self.assertEqual(c[i + 3], "tcg")  # terugval op software

    def test_network_is_user_nat_and_qmp_local_only(self):
        c = self.cmd("linux", arch="x86_64")
        self.assertIn("user,model=virtio-net-pci", c)
        self.assertTrue(any(x.startswith("tcp:127.0.0.1:4444") for x in c))

    def test_iso_and_memory(self):
        c = self.cmd("linux", arch="x86_64", cfg={"iso": "/x/a.iso"})
        self.assertEqual(c[c.index("-cdrom") + 1], "/x/a.iso")
        self.assertEqual(c[c.index("-m") + 1], "1024")

    def test_arm_needs_firmware(self):
        with self.assertRaises(vm.VmError):
            self.cmd("darwin", arch="aarch64")
        c = self.cmd("darwin", arch="aarch64", firmware="/f.fd")
        self.assertIn("virt", c)


class Windows11Tests(Base):
    cfg = {"name": "w", "ram_mb": 4096, "cpus": 2, "disk_gb": 64, "iso": "/x/w.iso",
           "windows11": True}

    def test_unattend_is_valid_xml_with_all_bypasses(self):
        import xml.dom.minidom
        x = vm.unattend_xml()
        xml.dom.minidom.parseString(x)
        for k in ("BypassTPMCheck", "BypassSecureBootCheck"):
            self.assertIn(f"/v {k} /t REG_DWORD /d 1", x)
        self.assertIn("HKLM\\SYSTEM\\Setup\\LabConfig", x)

    def test_command_attaches_autounattend_drive_and_uefi(self):
        c = vm.build_command(self.cfg, "qemu", Path("d.qcow2"), Path("p"), 1,
                             plat="linux", arch="x86_64",
                             unattend_dir="/v,m/unattend",
                             uefi=("/c.fd", "/vars.fd"))
        tekst = " ".join(c)
        self.assertIn("fat:ro:/v,,m/unattend", tekst)  # komma verdubbeld
        self.assertIn("usb-storage,drive=unatt", tekst)
        self.assertIn("if=pflash,format=raw,readonly=on,file=/c.fd", tekst)

    def test_windows_uses_inbox_drivers(self):
        c = " ".join(vm.build_command(self.cfg, "qemu", Path("d.qcow2"), Path("p"),
                                      1, plat="linux", arch="x86_64"))
        self.assertIn("ide-hd", c)
        self.assertIn("e1000e", c)
        self.assertNotIn("virtio", c)

    def test_plain_vm_has_no_extras(self):
        c = vm.build_command(dict(self.cfg, windows11=False), "qemu", Path("d"),
                             Path("p"), 1, plat="linux", arch="x86_64",
                             unattend_dir="/u", uefi=("/c", "/v"))
        self.assertNotIn("usb-storage,drive=unatt", " ".join(c))

    def test_toggle_and_status(self):
        with mock.patch.object(vm, "host_arch", return_value="x86_64"):
            self.fake_create("w11", windows11=True)
            self.assertIn("Windows 11-modus", vm.status("w11"))
            vm.set_windows11("w11", False)
            self.assertNotIn("Windows 11-modus", vm.status("w11"))

    def test_not_on_arm(self):
        with mock.patch.object(vm, "host_arch", return_value="aarch64"):
            with self.assertRaises(vm.VmError):
                vm.create("w11", windows11=True)


class LifecycleTests(Base):
    def test_create_list_status(self):
        cfg = self.fake_create("demo", ram_mb=1024, cpus=1, disk_gb=5)
        self.assertEqual(cfg["ram_mb"], 1024)
        self.assertEqual(vm.list_vms(), ["demo"])
        self.assertIn("gestopt", vm.status("demo"))
        with self.assertRaises(vm.VmError):
            self.fake_create("demo")

    def test_create_without_qemu_explains_install(self):
        with mock.patch.object(vm, "find_tool", return_value=None):
            with self.assertRaises(vm.VmError) as ctx:
                vm.create("demo")
        self.assertIn("Installeer", str(ctx.exception))
        self.assertEqual(vm.list_vms(), [])

    def test_failed_disk_creation_leaves_nothing_behind(self):
        def boom(*a, **k):
            raise OSError("geen ruimte")
        with mock.patch.object(vm, "find_tool", return_value="qemu-img"), \
                mock.patch.object(vm.subprocess, "run", boom):
            with self.assertRaises(vm.VmError):
                vm.create("demo")
        self.assertFalse((vm.VMS_DIR / "demo").exists())

    def test_missing_iso_rejected(self):
        with mock.patch.object(vm, "find_tool", return_value="qemu-img"):
            with self.assertRaises(vm.VmError):
                vm.create("demo", iso_path=str(self.tmp / "nope.iso"))

    def test_stop_when_not_running_and_unknown_vm(self):
        self.fake_create("demo")
        self.assertIn("draait niet", vm.stop("demo"))
        self.assertTrue(vm.vm_status("bestaatniet").startswith("FOUT"))

    def test_alive_detection(self):
        self.assertFalse(vm._alive(None))
        if os.name == "posix":
            self.assertTrue(vm._alive(os.getpid()))

    def test_start_without_qemu(self):
        self.fake_create("demo")
        with mock.patch.object(vm, "find_tool", return_value=None):
            self.assertIn("QEMU is niet gevonden", vm.vm_start("demo"))


class NewFeatureTests(Base):
    def w11(self, name="w"):
        with mock.patch.object(vm, "host_arch", return_value="x86_64"):
            return self.fake_create(name, windows11=True)

    def test_fullscreen_flag_in_command(self):
        self.w11()
        vm.set_fullscreen("w", True)
        c = vm.build_command(vm.load("w"), "q", Path("d"), Path("p"), 1,
                             plat="linux", arch="x86_64")
        self.assertIn("-full-screen", c)
        vm.set_fullscreen("w", False)
        c = vm.build_command(vm.load("w"), "q", Path("d"), Path("p"), 1,
                             plat="linux", arch="x86_64")
        self.assertNotIn("-full-screen", c)

    def test_unattend_variants_are_valid_xml(self):
        import xml.dom.minidom as md
        for bypass in (True, False):
            for inst in (True, False):
                md.parseString(vm.unattend_xml(bypass, inst))
        x = vm.unattend_xml(False, True)
        self.assertIn("FirstLogonCommands", x)
        self.assertNotIn("LabConfig", x)
        self.assertIn("LLMHub-Setup.exe", x)
        self.assertNotIn("FirstLogonCommands", vm.unattend_xml())

    def test_install_turns_on_windows_mode_and_off_follows(self):
        self.w11()
        vm.set_windows11("w", False)
        vm.set_install_llmhub("w", True)
        self.assertTrue(vm.load("w")["windows11"])
        self.assertTrue(vm.load("w")["install_llmhub"])
        vm.set_windows11("w", False)
        self.assertFalse(vm.load("w")["install_llmhub"])

    def test_start_copies_installer_and_writes_autounattend(self):
        self.w11()
        vm.set_install_llmhub("w", True)
        bron = self.tmp / "Setup.exe"
        bron.write_bytes(b"MZ" * 10)
        d = vm.vm_dir("w")

        class P:
            def __init__(s, cmd, **k):
                (d / "vm.pid").write_text("4242")

            def poll(s):
                return None
        with mock.patch.object(vm, "find_tool", return_value="/bin/q"), \
                mock.patch.object(vm, "guest_installer", return_value=bron), \
                mock.patch.object(vm, "_find_uefi_x86", return_value=None), \
                mock.patch.object(vm.subprocess, "Popen", P):
            uit = vm.start("w")
        self.assertIn("automatisch geinstalleerd", uit)
        self.assertEqual((d / "unattend" / "LLMHub-Setup.exe").read_bytes(), b"MZ" * 10)
        self.assertIn("FirstLogonCommands",
                      (d / "unattend" / "autounattend.xml").read_text())

    def test_installer_download_failure_is_reported_not_fatal(self):
        self.w11()
        vm.set_install_llmhub("w", True)
        d = vm.vm_dir("w")

        class P:
            def __init__(s, cmd, **k):
                (d / "vm.pid").write_text("4242")

            def poll(s):
                return None
        with mock.patch.object(vm, "find_tool", return_value="/bin/q"), \
                mock.patch.object(vm, "guest_installer", side_effect=OSError("offline")), \
                mock.patch.object(vm, "_find_uefi_x86", return_value=None), \
                mock.patch.object(vm.subprocess, "Popen", P):
            uit = vm.start("w")
        self.assertIn("gestart", uit)
        self.assertIn("LET OP", uit)

    def test_delete(self):
        self.w11()
        d = vm.vm_dir("w")
        (d / "vm.pid").write_text(str(os.getpid()))
        if os.name == "posix":
            with self.assertRaises(vm.VmError):  # draait nog
                vm.delete("w")
            (d / "vm.pid").unlink()
        self.assertIn("verwijderd", vm.delete("w"))
        self.assertFalse(d.exists())
        self.assertEqual(vm.list_vms(), [])
        with self.assertRaises(vm.VmError):
            vm.delete("w")

    def test_delete_refuses_path_tricks(self):
        with self.assertRaises(vm.VmError):
            vm.delete("../x")


class AutosaveMouseTests(Base):
    cfg = {"name": "d", "ram_mb": 1024, "cpus": 2, "disk_gb": 10, "iso": ""}

    def cmd(self, **kw):
        cfg = dict(self.cfg, **kw.pop("cfg", {}))
        return vm.build_command(cfg, "q", Path("d"), Path("p"), 1, plat=kw.pop(
            "plat", "linux"), arch="x86_64", **kw)

    def test_mouse_captured_by_default_on_gtk(self):
        c = self.cmd(gtk=True)
        self.assertIn("gtk,grab-on-hover=on", c)
        self.assertNotIn("usb-tablet,bus=xhci_tablet.0", c)

    def test_no_gtk_no_display_option(self):
        self.assertNotIn("-display", self.cmd(gtk=False))
        self.assertNotIn("-display", self.cmd(gtk=True, plat="darwin"))

    def test_capture_off_uses_absolute_tablet(self):
        c = self.cmd(cfg={"mouse_capture": False}, gtk=True)
        self.assertIn("usb-tablet,bus=xhci_tablet.0", c)
        self.assertNotIn("-display", c)

    def test_loadvm_and_uefi_vars_are_qcow2(self):
        c = self.cmd(cfg={"windows11": True}, loadvm="autosave",
                     uefi=("/c.fd", "/v.qcow2"))
        self.assertEqual(c[c.index("-loadvm") + 1], "autosave")
        self.assertIn("if=pflash,format=qcow2,file=/v.qcow2", " ".join(c))

    def test_setters_and_status_defaults(self):
        self.fake_create("a")
        self.assertIn("autosave", vm.status("a"))
        self.assertIn("muis vastgelegd", vm.status("a"))
        vm.set_autosave("a", False)
        vm.set_mouse_capture("a", False)
        s = vm.status("a")
        self.assertNotIn("autosave", s)
        self.assertNotIn("muis", s)

    def test_hmp_against_fake_server(self):
        import json
        import socket
        import threading
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        ontvangen = []

        def serve():
            c, _ = srv.accept()
            f = c.makefile("rw", encoding="utf-8", newline="\n")
            f.write('{"QMP": {}}\n')
            f.flush()
            for regel in f:
                ontvangen.append(json.loads(regel))
                f.write('{"return": ""}\n')
                f.flush()
        threading.Thread(target=serve, daemon=True).start()
        self.assertEqual(vm._hmp(srv.getsockname()[1], "savevm autosave", 5), "")
        srv.close()
        self.assertEqual(ontvangen[1]["arguments"]["command-line"], "savevm autosave")

    def test_restore_without_autosave_is_refused(self):
        self.fake_create("a")
        with mock.patch.object(vm, "find_tool", return_value="/bin/q"), \
                mock.patch.object(vm, "has_autosave", return_value=False):
            with self.assertRaises(vm.VmError):
                vm.start("a", restore=True)

    def test_several_vms_can_run_at_once_and_ram_is_checked(self):
        for n in ("a", "b"):
            self.fake_create(n, ram_mb=4096)
        with mock.patch.object(vm, "is_running", lambda n: n == "a"), \
                mock.patch.object(vm, "host_ram_mb", return_value=8192):
            self.assertIn("LET OP", vm.ram_warning("b", 4096))
        with mock.patch.object(vm, "is_running", lambda n: n == "a"), \
                mock.patch.object(vm, "host_ram_mb", return_value=65536):
            self.assertEqual(vm.ram_warning("b", 4096), "")

    def test_start_does_not_block_on_other_vms_running(self):
        self.fake_create("a")
        self.fake_create("b")
        d = vm.vm_dir("b")

        class P:
            def __init__(s, cmd, **k):
                (d / "vm.pid").write_text("4243")

            def poll(s):
                return None
        with mock.patch.object(vm, "find_tool", return_value="/bin/q"), \
                mock.patch.object(vm, "_has_gtk", return_value=False), \
                mock.patch.object(vm, "start_autosave"), \
                mock.patch.object(vm.subprocess, "Popen", P):
            (vm.vm_dir("a") / "vm.pid").write_text(str(os.getpid()))
            self.assertIn("gestart", vm.start("b"))


class BypassKeysTests(unittest.TestCase):
    def test_keys_for_letters_symbols_and_case(self):
        self.assertEqual(vm.keys_for("a-B"), [["a"], ["minus"], ["shift", "b"]])
        self.assertEqual(vm.keys_for("\\/ 1"), [["backslash"], ["slash"], ["spc"], ["1"]])
        with self.assertRaises(vm.VmError):
            vm.keys_for("é")

    def test_all_bypass_commands_can_be_typed(self):
        for cmd in vm.BYPASS_COMMANDS:
            self.assertTrue(vm.keys_for(cmd))

    def test_usb_drive_is_removable(self):
        c = vm.build_command({"name": "w", "ram_mb": 4096, "cpus": 2, "disk_gb": 64,
                              "iso": "", "windows11": True}, "q", Path("d"), Path("p"),
                             1, plat="linux", arch="x86_64", unattend_dir="/u")
        self.assertIn("usb-storage,drive=unatt,removable=on", " ".join(c))

    def test_qmp_protocol_against_fake_server(self):
        import json
        import socket
        import threading
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        ontvangen = []

        def serve():
            c, _ = srv.accept()
            f = c.makefile("rw", encoding="utf-8", newline="\n")
            f.write('{"QMP": {}}\n')
            f.flush()
            for regel in f:
                ontvangen.append(json.loads(regel))
                f.write('{"return": {}}\n')
                f.flush()
        threading.Thread(target=serve, daemon=True).start()
        vm._qmp_keys(srv.getsockname()[1], [["shift", "f10"], 0, ["a"]], pauze=0)
        srv.close()
        self.assertEqual(ontvangen[0]["execute"], "qmp_capabilities")
        self.assertEqual([k["data"] for k in ontvangen[1]["arguments"]["keys"]],
                         ["shift", "f10"])
        self.assertEqual(len(ontvangen), 3)

    def test_needs_running_vm(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(vm, "VMS_DIR", Path(tmp)):
            (Path(tmp) / "w").mkdir()
            (Path(tmp) / "w" / "vm.json").write_text(
                '{"name":"w","ram_mb":1,"cpus":1,"disk_gb":1}')
            with self.assertRaises(vm.VmError):
                vm.bypass_windows11_now("w")


class NoConsoleTests(Base):
    def test_no_console_window_flags_on_windows(self):
        with mock.patch.object(vm, "IS_WINDOWS", True):
            self.assertEqual(vm._hidden(), {"creationflags": vm.NO_WINDOW})
        with mock.patch.object(vm, "IS_WINDOWS", False):
            self.assertEqual(vm._hidden(), {})

    def test_status_check_does_not_spawn_processes(self):
        self.fake_create("demo")
        (vm.VMS_DIR / "demo" / "vm.pid").write_text(str(os.getpid()))
        with mock.patch.object(vm.subprocess, "run", side_effect=AssertionError), \
                mock.patch.object(vm.subprocess, "Popen", side_effect=AssertionError):
            if os.name == "posix":
                self.assertTrue(vm.is_running("demo"))


class AiToolTests(unittest.TestCase):
    def test_registered_and_no_delete_tool(self):
        import agent
        for naam in vm.TOOLS:
            self.assertIn(naam, agent.TOOLS_DOC)
            self.assertIn(naam, agent.SYSTEM_PROMPT)
        # verwijderen blijft bewust alleen voor de gebruiker (knop met bevestiging)
        self.assertFalse([n for n in vm.TOOLS if "delete" in n or "remove" in n])

    def test_tool_errors_are_text(self):
        self.assertTrue(vm.vm_create("../evil").startswith("FOUT"))


if __name__ == "__main__":
    unittest.main()
