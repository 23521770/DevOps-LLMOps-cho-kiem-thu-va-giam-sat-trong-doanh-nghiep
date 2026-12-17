"""Materialize đúng byte corpus của KB: chỉ đổi kiểu xuống dòng khi checksum chứng minh tương đương."""
import subprocess
import sys

SOURCE_SHA = 'ec914248090637c68dc5f2f3a60a54d57dd6851fdbef42127ae4540719ddbafd'
KB_SHA = '823431e59c43ba064a4e924cef63c35bacc008c36066b17c82ee9cbfd0672b66'
CORPUS_PATH = '/runtime-corpus/bidding_knowledge_corpus.jsonl'

# Cùng chương trình này được review và chạy trong initContainer; không tải model/gọi provider.
PROGRAM = r'''import hashlib,json,os,sys,tempfile
from pathlib import Path
source,manifest,target=map(Path,sys.argv[1:4])
def require(ok,message):
 if not ok:raise ValueError(message)
sha=lambda raw:hashlib.sha256(raw).hexdigest()
require(source.is_file() and 0<source.stat().st_size<=32*1024*1024,'Corpus source không hợp lệ')
data=json.loads(manifest.read_text(encoding='utf-8'))
require(data.get('schema_version')==1 and data.get('status')=='ready','KB manifest chưa ready')
expected=data.get('recipe',{}).get('corpus_hash')
require(isinstance(expected,str) and len(expected)==64,'Thiếu corpus hash của KB')
raw=source.read_bytes();lf=raw.replace(b'\r\n',b'\n')
variants=[('original',raw),('LF',lf),('CRLF',lf.replace(b'\n',b'\r\n'))]
matches=[(name,value) for name,value in variants if sha(value)==expected]
require(bool(matches),'Corpus khác nội dung KB; không sửa manifest hoặc bỏ qua hash')
mode,contents=matches[0]
rows=contents.decode('utf-8').splitlines()
require(len(rows)==data.get('documents') and all(isinstance(json.loads(row),dict) for row in rows),'Corpus JSONL/count khác KB')
require(target.is_absolute() and target.parent.is_dir() and not target.is_symlink(),'Output không hợp lệ')
if target.exists():
 require(target.is_file() and sha(target.read_bytes())==expected,'Output đã có nội dung khác; không ghi đè')
else:
 fd,name=tempfile.mkstemp(prefix='.corpus-',dir=target.parent)
 try:
  with os.fdopen(fd,'wb') as output:
   output.write(contents);output.flush();os.fsync(output.fileno())
  try:os.link(name,target)
  except FileExistsError:
   require(not target.is_symlink() and sha(target.read_bytes())==expected,'Output đổi đồng thời; không ghi đè')
 finally:Path(name).unlink(missing_ok=True)
require(sha(target.read_bytes())==expected,'Corpus output sai hash')
print(json.dumps({'status':'KB_CORPUS_BYTES_READY','representation':mode,'corpus_sha256':expected,'documents':len(rows),'bytes':len(contents)},sort_keys=True))
'''


if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit('Dùng: rag_corpus_compat.py SOURCE_JSONL READY_MANIFEST OUTPUT_JSONL')
    raise SystemExit(subprocess.call([sys.executable, '-c', PROGRAM, *sys.argv[1:]]))
