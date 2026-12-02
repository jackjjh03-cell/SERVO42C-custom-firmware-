import tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
from studio.flash_workflow import FlashSession,launch_programmer
import test_studio_r02_recovery as recovery_tests
from tools.factory_core.export_application import LIMIT,decode

class FlashWorkflowTests(unittest.TestCase):
    def test_update_sequence_and_reserved_comparison(self):
        stock,raw,manifest=recovery_tests.NativeRecoveryTests().fixture()
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);a=root/"a.bin";b=root/"b.bin";post=root/"post.bin"
            a.write_bytes(stock);b.write_bytes(stock)
            (root/"R02-application.hex").write_bytes(raw)
            (root/"R02-BUILD.json").write_text(json.dumps(manifest))
            s=FlashSession(root)
            with self.assertRaises(ValueError):s.verify(post)
            with self.assertRaises(ValueError):s.check_backups(a,a)
            s.check_backups(a,b)
            self.assertEqual(s.application_path(),(root/"R02-application.hex").resolve())
            altered=bytearray(stock);altered[0x100]^=1;a.write_bytes(altered);b.write_bytes(altered)
            with self.assertRaisesRegex(ValueError,"Unrecognized application layout"):s.check_backups(a,b)
            self.assertIsNone(s.backup)
            a.write_bytes(stock);b.write_bytes(stock);s.check_backups(a,b)
            (root/"R02-application.hex").write_bytes(raw+b" ")
            with self.assertRaisesRegex(ValueError,"Application file changed"):s.application_path()
            (root/"R02-application.hex").write_bytes(raw)
            post.write_bytes(decode(raw.decode("ascii"))+stock[LIMIT:])
            self.assertTrue(s.verify(post)["matches"])
            changed=bytearray(post.read_bytes());changed[LIMIT]^=1;post.write_bytes(changed)
            self.assertEqual(s.verify(post)["reserved_differences"],1)
            b.write_bytes(changed)
            with self.assertRaisesRegex(ValueError,"changed on disk"):s.verify(post)
            self.assertIsNone(s.backup)
    def test_programmer_launch_has_no_cli_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            exe=Path(directory)/"HDSC.exe";exe.write_bytes(b"test")
            with patch("studio.flash_workflow.subprocess.Popen") as launch:
                launch_programmer(exe)
                launch.assert_called_once_with([str(exe.resolve())],cwd=str(exe.parent.resolve()),shell=False)
            with self.assertRaises(ValueError):launch_programmer(exe.with_suffix(".cmd"))
