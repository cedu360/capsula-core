# --- bootstrap: permite rodar de qualquer lugar (o pacote vive em <repo>/capsula) ---
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[2] / 'capsula'))
# --- fim do bootstrap ---

from capsula.core.capsula_engine import CapsulaEngine
import hashlib

def sha(path):
    h = hashlib.sha256()
    with open(path,"rb") as f:
        h.update(f.read())
    return h.hexdigest()

with open("engine_test.txt","w") as f:
    f.write("capsula engine funcionando\n" * 1000)

e = CapsulaEngine()

ok, msg, *_ = e.compress("engine_test.txt")
print("COMPRESS:", ok, msg)

with open("engine_test.txt.caps","rb") as f:
    caps_data = f.read()

ok, msg = e.decompress(caps_data, "engine_restored.txt")
print("DECOMPRESS:", ok, msg)

print("HASH IN :", sha("engine_test.txt"))
print("HASH OUT:", sha("engine_restored.txt"))

assert sha("engine_test.txt") == sha("engine_restored.txt")
print("ENGINE 100% OK")