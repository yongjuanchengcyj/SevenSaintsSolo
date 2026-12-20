"""Generate local comparison features, without retaining downloaded images."""
import json,sys,time,urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
import numpy as np
import cv2

def feature(im):
    h,w=im.shape[:2]
    # Ignore the outer frame, cost, HP and quantity overlays.
    x=im[round(h*.19):round(h*.79),round(w*.12):round(w*.88),:3]
    x=cv2.resize(x,(12,17),interpolation=cv2.INTER_AREA).astype(np.float32)
    gray=x.mean(2)
    contrast=gray-gray.mean()
    chroma=x-gray[:,:,None]
    y=np.concatenate((contrast.ravel(),.73*chroma.ravel()))
    return np.round(1000*y/max(np.linalg.norm(y),1)).astype(np.int16)

def fetch(i):
    for attempt in range(3):
        try:
            url=f'https://static-data.piovium.org/api/v5/image/{i}?thumbnail=true&type=unspecified'
            req=urllib.request.Request(url,headers={'User-Agent':'SevenSaintsSolo collection index'})
            with urllib.request.urlopen(req,timeout=12) as resp:
                b=resp.read(500000)
            im=cv2.imdecode(np.frombuffer(b,np.uint8),cv2.IMREAD_COLOR)
            if im is None or not 1.55<im.shape[0]/im.shape[1]<1.88: raise ValueError('shape')
            return feature(im).tolist()
        except Exception as exc:
            if attempt==2: print(i,type(exc).__name__,flush=True)
            time.sleep(1+attempt)

if __name__=='__main__':
    base=Path(sys.argv[1])
    data=json.loads((base/'catalog.json').read_text(encoding='utf8'))
    ids=[r['id'] for r in data['rows'] if r['deck']]
    dest=base/'faces.json'
    cache=json.loads(dest.read_text(encoding='utf8')) if dest.exists() else {}
    def save():
        tmp=dest.with_suffix('.part')
        tmp.write_text(json.dumps(cache,separators=(',',':')),encoding='utf8')
        tmp.replace(dest)
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs={pool.submit(fetch,i):i for i in ids if str(i) not in cache}
        for f in as_completed(jobs):
            if result:=f.result():
                cache[str(jobs[f])]=result
                if len(cache)%40==0:
                    save()
                    print('indexed',len(cache),flush=True)
    save()
    print(len(cache),'of',len(ids))
