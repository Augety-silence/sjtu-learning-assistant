"""在 Mac 上压缩已验证应用，解包比对后生成 SHA256。"""
from pathlib import Path
import hashlib
import subprocess
import sys
import tempfile

from prepare_release_evidence import tree_digest

app = Path(sys.argv[1]).resolve()
output = Path(sys.argv[2]).resolve()
if sys.platform != "darwin" or not app.is_dir() or app.suffix != ".app":
    raise ValueError("必须在 macOS 上指定存在的 .app 应用")
if output.exists():
    raise FileExistsError(f"ZIP 输出已存在：{output}")
subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
subprocess.run(
    ["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(app), str(output)],
    check=True,
)
with tempfile.TemporaryDirectory() as temporary:
    subprocess.run(["ditto", "-x", "-k", str(output), temporary], check=True)
    extracted = Path(temporary) / app.name
    if not extracted.is_dir() or tree_digest(extracted) != tree_digest(app):
        raise ValueError("ZIP解包后的应用与已验证应用不一致")
    subprocess.run(
        ["codesign", "--verify", "--deep", "--strict", str(extracted)], check=True
    )
hash_value = hashlib.sha256(output.read_bytes()).hexdigest()
output.with_name(output.name + ".sha256").write_text(
    hash_value + "  " + output.name + "\n", encoding="ascii"
)
print(output.name, hash_value)
