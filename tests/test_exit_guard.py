"""No host process. Reuse the axis fixture to exercise the pre-receipt checks."""
from pathlib import Path
import runpy
import tempfile
import unittest

OLD = runpy.run_path(str(Path(__file__).with_name("test_servo_axis.py")))
RUN = OLD["RUN"]


class CloseTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "lab/models").mkdir(parents=True)

    def verify(self, fault=None):
        records, events = OLD["probe_evidence"](False)
        i = next(j for j, e in enumerate(events) if e["stage"] == "modules_pre_shutdown")
        if fault != "scope":
            events.insert(i, dict(events[i], stage="document_scope_drained", details={"documents": 0}))
        s, w = records["lab/supervisor"], records["lab/worker"]
        for doc in (s, w):
            doc.update(document_scope_drained=True, application_rcw_remaining=0, release_samples=12,
                       release_idle_ms=3041, release_quiet=True)
        if fault == "incident":
            records["after"]["logs"]["hits"] = [{"id": 1000}]
        elif fault == "module":
            records["lab/modules-pre_close"]["names"] = ["MechRunbook.Addin.dll"]
        elif fault and fault != "scope":
            w[fault[0]] = fault[1]
        OLD["FunctionalExitTest"].store(self, records, events)
        RUN["close_audit"](self.root, s, w)

    def test_clean_gate_cannot_write_receipt(self):
        self.verify()
        self.assertFalse((self.root / "checked.json").exists())

    def test_reject_incomplete_shutdown(self):
        for fault in ("scope", "incident", "module", ("application_rcw_remaining", 1), ("release_quiet", False),
                      ("release_samples", 3), ("release_idle_ms", 1234), ("sw_exit_confirmed", False),
                      ("sw_exit_hex", "0xC0000005"), ("sw_pid", 40), ("job", "other"),
                      ("bytes_unchanged", False), ("close_posted", False), ("document_scope_drained", False)):
            with self.subTest(fault=fault), self.assertRaises((ValueError, RuntimeError)):
                self.verify(fault)
        self.assertFalse((self.root / "checked.json").exists())


if __name__ == "__main__":
    unittest.main()

