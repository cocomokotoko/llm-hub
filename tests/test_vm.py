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


class AiToolTests(unittest.TestCase):
    def test_registered_and_no_delete_tool(self):
        import agent
        for naam in vm.TOOLS:
            self.assertIn(naam, agent.TOOLS_DOC)
            self.assertIn(naam, agent.SYSTEM_PROMPT)
        self.assertFalse([n for n in vm.TOOLS if "delete" in n or "remove" in n])

    def test_tool_errors_are_text(self):
        self.assertTrue(vm.vm_create("../evil").startswith("FOUT"))


if __name__ == "__main__":
    unittest.main()
