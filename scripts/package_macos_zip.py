"""在 Mac 上压缩已验证应用，解包比对后生成 SHA256。"""
from pathlib import Path
import hashlib,subprocess,sys,tempfile
from prepare_release_evidence import tree_digest
app=Path(sys.argv[1]).resolve();output=Path(sys.argv[2]).resolve()
assert sys.platform == 'darwin' and app.is_dir() and app.suffix == '.app'
assert not output.exists()
subprocess.run(['codesign','--verify','--deep','--strict',str(app)],check=True)
subprocess.run(['ditto','-c','-k','--sequesterRsrc','--keepParent',str(app),str(output)],check=True)
with tempfile.TemporaryDirectory() as temporary:
 subprocess.run(['ditto','-x','-k',str(output),temporary],check=True)
 extracted=Path(temporary)/app.name
 assert tree_digest(extracted)==tree_digest(app), 'ZIP解包后的应用与已验证应用不一致'
 subprocess.run(['codesign','--verify','--deep','--strict',str(extracted)],check=True)
hash_value=hashlib.sha256(output.read_bytes()).hexdigest()
output.with_name(output.name+'.sha256').write_text(hash_value+'  '+output.name+'\n',encoding='ascii')
print(output.name,hash_value)
