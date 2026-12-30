import hashlib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from rotate import FILES, rotate


class RotationTest(unittest.TestCase):
    def test_retention(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            backups = []
            for day in range(1, 10):
                for hour in range(5):
                    path = root / f"202612{day:02}T{hour:02}0000Z-{'a' * 40}"
                    path.mkdir()
                    for name in FILES:
                        (path / name).write_bytes(b"test")
                    digest = hashlib.sha256(b"test").hexdigest()
                    (path / "SHA256SUMS").write_text("".join(f"{digest}  {n}\n" for n in FILES))
                    backups.append(path)
            (backups[0] / FILES[0]).write_bytes(b"bad")
            link = root / ("20261101T000000Z-" + "a" * 40)
            link.symlink_to(backups[0])
            with self.assertRaises(ValueError):
                rotate(backups[0])
            self.assertTrue(all(p.exists() for p in backups))
            rotate(backups[-1])
            expected = {link, backups[0], *backups[-3:], *backups[14::5]}
            self.assertEqual(set(root.iterdir()), expected)


if __name__ == "__main__":
    unittest.main()
