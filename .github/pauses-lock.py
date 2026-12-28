# Takes the two new locks out again, to compare on one machine.
import pathlib, sys
for name, new, old in (("keyed/keyed.py", "with self.writing, closing(", "with closing("),
                       ("page/serve.py", "with self.lock:  # Waiting", "if True:  # Waiting")):
    path = pathlib.Path(sys.argv[1]) / name
    text = path.read_text()
    assert text.count(new) == 1
    path.write_text(text.replace(new, old))
