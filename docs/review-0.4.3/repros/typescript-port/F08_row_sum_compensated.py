# Python >= 3.12: builtin sum() over floats is compensated (Neumaier); the port adds left to right.
import sys, json; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured import trace
print("PY", sys.version.split()[0])
for text, rows in [("The four came to 5,819.95.", [[1017.65, 1484.64, 1486.97, 1830.69]])]:
    m = trace(text, rows, ignore_below=0).to_dict()["figures"][0]["match"]
    print("PY", json.dumps(m, ensure_ascii=False))
