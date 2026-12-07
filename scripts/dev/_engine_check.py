# --- bootstrap: permite rodar de qualquer lugar (o pacote vive em <repo>/capsula) ---
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[2] / 'capsula'))
# --- fim do bootstrap ---


from capsula.core.capsula_engine import CapsulaEngine
import hashlib

def sha(p):
    h = hashlib.sha256()
    with open(p,"rb") as f: h.update(f.read())
    return h.hexdigest()

e = CapsulaEngine()
ok, msg, *_ = e.compress("engine_test.txt")
print("COMPRESS:", ok, msg)

ok, msg = e.decompress_file("engine_test.txt.caps", "engine_restored.txt")
print("DECOMPRESS:", ok, msg)

print("ORIGINAL :", sha("engine_test.txt"))
print("RESTORED :", sha("engine_restored.txt"))

assert sha("engine_test.txt") == sha("engine_restored.txt")
print("ENGINE_OK")
