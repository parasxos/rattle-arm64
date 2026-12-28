# The keyed store with one more lock, to see what the long waits of several clients come from.
import pathlib, sys
path = pathlib.Path(sys.argv[1]) / "keyed/keyed.py"
text = path.read_text()
new = text.replace("    def transaction(self):\n        with closing(", "    def transaction(self):\n        with self.storage, closing(")
new = new.replace("self.sending = {}, threading.Lock(), threading.Lock()", "self.sending = {}, threading.Lock(), threading.Lock()\n        self.storage = threading.Lock()")
assert new.count("self.storage") == 2
path.write_text(new)
path = pathlib.Path(sys.argv[1]) / "live.py"
text = path.read_text()
new = text.replace("def operate(args, code=None, digest=None):", "import threading\nSTORAGE = threading.Lock()\n\n\ndef operate(args, code=None, digest=None):\n    with STORAGE:\n        return operated(args, code, digest)\n\n\ndef operated(args, code=None, digest=None):", 1)
assert new != text
path.write_text(new)
