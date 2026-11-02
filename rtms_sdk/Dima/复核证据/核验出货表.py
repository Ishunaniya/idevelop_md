"""限定本目录四份 BIFF8 出货表的只读摘要，不输出设备标识或密钥。"""
from pathlib import Path
import struct,collections,json,datetime
U=lambda b,o=0:struct.unpack_from('<I',b,o)[0]
def stream(p):
 b=p.read_bytes();ss=1<<struct.unpack_from('<H',b,30)[0];fatids=[U(b,i) for i in range(76,512,4) if U(b,i)<0xfffffffa]
 fat=[]
 for i in fatids:fat+=list(struct.unpack('<'+'I'*(ss//4),b[(i+1)*ss:(i+2)*ss]))
 def chain(i):
  out=bytearray();seen=set()
  while i<0xfffffffa:
   if i in seen:raise ValueError('cycle')
   seen.add(i);out.extend(b[(i+1)*ss:(i+2)*ss]);i=fat[i]
  return out
 directory=chain(U(b,48))
 for i in range(0,len(directory),128):
  d=directory[i:i+128];n=struct.unpack_from('<H',d,64)[0];name=d[:max(0,n-2)].decode('utf-16le')
  if name in ['Workbook','Book']:
   size=struct.unpack_from('<Q',d,120)[0];assert size>=4096,'mini stream';return chain(U(d,116))[:size]
def records(b):
 o=0
 while o+4<=len(b):
  k,n=struct.unpack_from('<HH',b,o);o+=4;yield k,b[o:o+n];o+=n
summary=[];seen=collections.defaultdict(set)
for p in sorted(Path('/mnt/hgfs/Chongqing_Dima/出货信息').glob('*.xls')):
 rs=list(records(stream(p)));sst=[];cells={};nums=[]
 for k,b in rs:
  if k==0xfc:
   total,unique=struct.unpack_from('<II',b);o=8
   for i in range(unique):
    n=struct.unpack_from('<H',b,o)[0];flag=b[o+2];o+=3;rich=struct.unpack_from('<H',b,o)[0] if flag&8 else 0;o+=2 if flag&8 else 0;ext=U(b,o) if flag&4 else 0;o+=4 if flag&4 else 0
    sz=n*(2 if flag&1 else 1);sst.append(b[o:o+sz].decode('utf-16le' if flag&1 else 'latin1'));o+=sz+rich*4+ext
  elif k==0xfd:
   r,c,xf,idx=struct.unpack_from('<HHHI',b);cells[(r,c)]=sst[idx]
  elif k==0x27e:
   r,c,xf,v=struct.unpack_from('<HHHI',b)
   if v&2:val=struct.unpack('<i',struct.pack('<I',v))[0]>>2
   else:val=struct.unpack('<d',struct.pack('<II',0,v&0xfffffffc))[0]
   if v&1:val/=100
   cells[(r,c)]=val;nums.append({'row':r+1,'column':c+1,'numeric':val,'excel_date':str(datetime.date(1899,12,30)+datetime.timedelta(days=val)) if 40000<val<50000 else None})
 headers={c:v for (r,c),v in cells.items() if r==0};pass
 pass
 # Count rows with device-like strings in the serial/device-ID column, selected from header names.
 columns={c:v for c,v in headers.items() if any(n in str(v).lower() for n in ['imei','imsi','telemoduleid','devicesecret'])}
 pass
 counts={str(c):sum(1 for (r,cc),v in cells.items() if r>0 and cc==c and v!='') for c in columns}
 pass
 for c,h in columns.items():
  for (r,cc),v in cells.items():
   if r>0 and cc==c and v:seen[str(h)].add(str(v))
 summary.append({'file':p.name,'headers':headers,'nonempty_counts':counts,'numeric_cells':nums})
Path('/home/tronlong/lyp/perCode/idevelop_md/rtms_sdk/Dima/复核证据/出货表核验摘要.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
print('UNIQUE_COUNTS',{k:len(v) for k,v in seen.items()})
