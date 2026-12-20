"""Build a separate one-file release using this exact local live12 as the base.
Requires CPython 3.13. No PyInstaller installation or original project needed.
"""
import hashlib
import marshal
from pathlib import Path
import struct
import sys
import zlib

HERE=Path(__file__).resolve().parent
EXPECTED='0c2a303b41601c8d0507c75aa86a43fe8ffd59e74ad4da8cc3b7314cdebe62d5'
COOKIE=struct.Struct('!8sIIII64s')
HEADER=struct.Struct('!IIIIBc')

def bootstrap(raw):
    original=marshal.loads(raw)
    if 'live12' not in original.co_consts:
        raise ValueError('Version mismatch')
    original=original.replace(co_consts=tuple('live18' if v=='live12' else v for v in original.co_consts))
    # Pin the exact sources at build time. The executable never loads loose
    # Python scripts from the desktop or working directory.
    sources={name:(HERE/(name+'.py')).read_text(encoding='utf8')
             for name in ('tactics','collection_scan','planner','deck_import','offline_ui','live18','test_live18')}
    for name,data in sources.items():
        compile(data,name+'.py','exec')
    start="""
import types, sys, marshal, os
from pathlib import Path
def _embedded(name,source):
    mod=types.ModuleType(name)
    mod.__file__=str(Path(__file__).parent/(name+'.py'))
    sys.modules[name]=mod
    exec(compile(source,mod.__file__,'exec'),mod.__dict__)
    return mod
_embedded('tactics',TACTICS)
_embedded('deck_import',IMPORT18)
_embedded('collection_scan',SCAN18)
_embedded('planner',PLAN18)
_embedded('offline_ui',UI18)
_patch=_embedded('live18',SRC18)
_patch.install()
_app=types.ModuleType('solo_app')
_app.__file__=__file__
sys.modules[_app.__name__]=_app
exec(marshal.loads(APP12),_app.__dict__)
_patch.install_app(_app)
if '--self-test' in sys.argv or '--replay-local' in sys.argv:
    logdir=Path(os.environ['LOCALAPPDATA'])/'SevenSaintsSolo'
    logdir.mkdir(exist_ok=True,parents=True)
    with (logdir/'live18-test.txt').open('w',encoding='utf8') as fp:
        try:
            checks=_embedded('test_live18',TEST18).check(Path(__file__).parent/'assets','--replay-local' in sys.argv)
            if '--self-test' not in sys.argv: sys.argv.append('--self-test')
            _app.main()
            print('live18 OK',len(checks),'checks + live12 self-test',file=fp)
            print(*checks,sep='\\n',file=fp)
        except Exception:
            import traceback
            traceback.print_exc(file=fp)
            raise
else:
    _app.main()
"""
    data='TACTICS='+repr(sources['tactics'])+'\nSCAN18='+repr(sources['collection_scan'])+'\nPLAN18='+repr(sources['planner'])+'\nIMPORT18='+repr(sources['deck_import'])+'\nUI18='+repr(sources['offline_ui'])+'\nSRC18='+repr(sources['live18'])+'\nTEST18='+repr(sources['test_live18'])+'\nAPP12='+repr(marshal.dumps(original))+'\n'+start
    return marshal.dumps(compile(data,'app.py','exec'))

def build(source,destination):
    if sys.version_info[:2]!=(3,13): raise RuntimeError('Use Python 3.13')
    original=source.read_bytes()
    if hashlib.sha256(original).hexdigest()!=EXPECTED: raise ValueError('Expected unmodified live12')
    if source.resolve()==destination.resolve(): raise ValueError('Keep live12 separate')
    magic,size,off,length,ver,dll=COOKIE.unpack(original[-COOKIE.size:])
    base=len(original)-size
    body=bytearray()
    toc=bytearray()
    changed=0
    def add(name,kind,compressed,raw_size,content):
        key=name.encode('utf-8')+b'\0'
        n=(HEADER.size+len(key)+15)//16*16
        toc.extend(HEADER.pack(n,len(body),len(content),raw_size,compressed,kind))
        toc.extend(key.ljust(n-HEADER.size,b'\0'))
        body.extend(content)
    i=base+off
    while i<base+off+length:
        n,pos,packed,raw,z,kind=HEADER.unpack_from(original,i)
        name=original[i+HEADER.size:i+n].rstrip(b'\0').decode('utf-8')
        data=original[base+pos:base+pos+packed]
        if name=='app' and kind==b's':
            raw_app=bootstrap(zlib.decompress(data) if z else data)
            data,raw,z=zlib.compress(raw_app),len(raw_app),1
            changed+=1
        add(name,kind,z,raw,data)
        i+=n
    if changed!=1: raise ValueError('Invalid app entry')
    for f in sorted((HERE/'assets').glob('*.png')):
        data=f.read_bytes()
        add('assets\\'+f.name,b'x',1,len(data),zlib.compress(data))
    cookie=COOKIE.pack(magic,len(body)+len(toc)+COOKIE.size,len(body),len(toc),ver,dll)
    with destination.open('xb') as out:
        for piece in (original[:base],body,toc,cookie): out.write(piece)
    print('Built',destination)

if __name__=='__main__':
    build(Path(sys.argv[1]),Path(sys.argv[2]))
