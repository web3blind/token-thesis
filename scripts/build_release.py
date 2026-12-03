"""Build a sanitized LOCAL source release; never uploads, publishes or includes runtime state."""
from hashlib import sha256
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
TOP=['.gitignore','.env.example','pyproject.toml','requirements.lock','README.md','VERIFY.md','LICENSE']
SUFFIXES={'.py','.sh','.md','.html','.png','.yml','.yaml'}


def main():
    paths=[ROOT/name for name in TOP]
    for folder in ('src','tests','scripts','skills','docs','.github'):
        d=ROOT/folder
        if d.exists():paths.extend(p for p in d.rglob('*') if p.is_file() and p.suffix in SUFFIXES and '__pycache__' not in p.parts)
    paths=sorted(set(paths))
    if any(not p.is_file() or p.is_symlink() for p in paths):raise ValueError('Missing or symlinked release input.')
    keys=[]
    secret_file=ROOT/'.env'
    if secret_file.exists():
        keys=[line.split('=',1)[1].strip().strip('"\'').encode() for line in secret_file.read_text().splitlines() if line.startswith('COINGECKO_API_KEY=') and line.split('=',1)[1].strip()]
    # The source release must not depend on operator-specific paths or personal registration.
    forbidden=keys+[str(Path.home()).encode()]
    for p in paths:
        content=p.read_bytes()
        if any(value and value in content for value in forbidden):raise ValueError('Sensitive/local-only release input detected (content suppressed).')
    out=ROOT/'submission';out.mkdir(exist_ok=True)
    archive=out/'token-thesis-1.0.0-source.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in paths:z.write(p,'token-thesis/'+p.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None:raise ValueError('Source archive integrity failed.')
        names=z.namelist()
        if any(n.endswith('/.env') or '/state/' in n or n.endswith(('PLAN.md','API_ACCESS.md','RESULT.md')) for n in names):raise ValueError('Private artifact included.')
    receipt={'archive':archive.name,'files':len(paths),'bytes':archive.stat().st_size,'sha256':sha256(archive.read_bytes()).hexdigest(),'secret_scan':'clean','published':False}
    (out/'release-receipt.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(receipt,indent=2))


if __name__=='__main__':main()
