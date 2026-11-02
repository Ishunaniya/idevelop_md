"""只读核验交接原件，输出结构统计和脱敏摘要；不执行原件内程序。"""
from pathlib import Path
from collections import Counter,defaultdict
import json,hashlib,zipfile,struct,xml.etree.ElementTree as E,re,io
ROOT=Path('/mnt/hgfs/Chongqing_Dima')
OUT=Path('/home/tronlong/lyp/perCode/idevelop_md/rtms_sdk/Dima/复核证据/原件核验摘要.json')
S={'root':str(ROOT),'date':'2026-11-01'}
files=[f for f in ROOT.rglob('*') if f.is_file()]
owned=[f for f in files if 'venv' not in f.relative_to(ROOT).parts]
def rel(f):return str(f.relative_to(ROOT))
def sha(b):return hashlib.sha256(b).hexdigest()
S['inventory']={'all':len(files),'bytes':sum(f.stat().st_size for f in files),'project':len(owned),'top':dict(Counter(f.relative_to(ROOT).parts[0] if len(f.relative_to(ROOT).parts)>1 else '<root>' for f in files)),'extensions':dict(Counter(f.suffix for f in owned))}
S['protected']=[]
for f in owned:
 with f.open('rb') as h:b=h.read(160)
 if b'E-SafeNet' in b:S['protected'].append(rel(f))
S['documents']=[]
for f in sorted(ROOT.rglob('*.docx')):
 d={'path':rel(f),'bytes':f.stat().st_size,'sha256':sha(f.read_bytes()),'zip':zipfile.is_zipfile(f)}
 if d['zip']:
  with zipfile.ZipFile(f) as z:
   r=E.fromstring(z.read('word/document.xml'));ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
   paragraphs=[''.join(t.text or '' for t in p.findall('.//w:t',ns)) for p in r.findall('.//w:p',ns)]
   d.update(paragraphs=len(paragraphs),embedded_images=len([n for n in z.namelist() if n.startswith('word/media/')]),has_GB32950=any('GB32950' in x for x in paragraphs))
 S['documents'].append(d)
N={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
def read_xlsx(f):
 with zipfile.ZipFile(f) as z:
  ss=[]
  if 'xl/sharedStrings.xml' in z.namelist():ss=[''.join(x.itertext()) for x in E.fromstring(z.read('xl/sharedStrings.xml')).findall('s:si',N)]
  sheets={}
  for name in sorted(n for n in z.namelist() if re.match(r'xl/worksheets/sheet\d+\.xml$',n)):
   rows=[]
   for r in E.fromstring(z.read(name)).findall('.//s:sheetData/s:row',N):
    row={}
    for c in r.findall('s:c',N):
     v=c.find('s:v',N);t=c.attrib.get('t'); val=v.text if v is not None else None
     if t=='s' and val is not None:val=ss[int(val)]
     elif t=='inlineStr':val=''.join(x.text or '' for x in c.findall('.//s:t',N))
     row[re.sub(r'\d','',c.attrib['r'])]=val
    rows.append(row)
   sheets[name]=rows
  return sheets
S['workbooks']=[];books={}
for f in sorted(ROOT.rglob('*.xlsx')):
 d={'path':rel(f),'zip':zipfile.is_zipfile(f),'sha256':sha(f.read_bytes())}
 if d['zip']:
  books[rel(f)]=read_xlsx(f);d['rows']={k:len(v) for k,v in books[rel(f)].items()}
 S['workbooks'].append(d)
def points(v):
 if isinstance(v,dict):
  if all(k in v for k in ['nm','ofs','len']):yield v
  for x in v.values():yield from points(x)
 elif isinstance(v,list):
  for x in v:yield from points(x)
S['json']=[];js={}
for f in sorted(ROOT.rglob('*.json')):
 if 'venv' in f.parts:continue
 try:
  b=f.read_bytes();d=json.loads(b);js[rel(f)]=d
  S['json'].append({'path':rel(f),'sha256':sha(b),'dev_points':len(list(points(d.get('dev',[])))),'apps':[{'nm':a['nm'],'params':[{'nm':p['nm'],'cbidx':p.get('cbidx'),'multiplex':p.get('multiplex')} for p in a.get('params',[])]} for a in d.get('app',[])]})
 except Exception as e:S['json'].append({'path':rel(f),'error':type(e).__name__})
customer=js['rtms固件/v1.3_20240625/客户点表.json'];cp=list(points(customer['dev']))
rows=books['rtms固件/v1.2_20240617/测试记录/客梯车500K全量.xlsx']
S['customer_workbook']={}
for k,v in rows.items():
 # Find the field name column by the largest intersection with the customer JSON.
 names={p['nm'] for p in cp};best=max(((len(names & {str(r.get(c)) for r in v}),c) for c in {c for r in v for c in r}),default=(0,''))
 if best[0]:
  c=best[1];wsnames={str(r[c]) for r in v if r.get(c) and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',str(r[c])) and str(r[c])!='nm'}
  S['customer_workbook'][k]={'field_column':c,'intersection':best[0],'json_only':sorted(names-wsnames),'workbook_only':sorted(wsnames-names),'duplicates':dict((n,k) for n,k in Counter(r.get(c) for r in v if r.get(c)).items() if k>1)}
# Exact archived member comparisons (read in memory, never extract).
S['archive_checks']=[]
zf=ROOT/'rtms固件/v1.2_20240617/image_ec200a_ytl_pro_dima_rtms_B1808013562_20240618.zip';target=zf.with_suffix('')
with zipfile.ZipFile(zf) as z:
 for n in z.namelist():
  if n.endswith('/'):continue
  f=target/Path(n).name
  if f.is_file():
   a=sha(z.read(n));b=sha(f.read_bytes());S['archive_checks'].append({'member':Path(n).name,'same':a==b,'zip_sha256':a,'directory_sha256':b})
S['logs']=[];full={};pat=re.compile(r'^(\d+)\s+0x([0-9A-Fa-f]+)\s+(\S+)\s+ext\s+data\s+0x8\s+((?:[0-9A-Fa-f]{2}\s*){8})')
for f in sorted((ROOT/'测试记录/复用帧实车抓包-20240701').glob('*.txt')):
 cnt=Counter();idx=defaultdict(set);counts=Counter();volts=[];temps=[];lines=0
 for l in f.read_text().splitlines():
  lines+=1;m=pat.match(l)
  if not m:continue
  cid=int(m[2],16);b=bytes.fromhex(m[4]);cnt[cid]+=1
  if cid==0x18E3EFF3:counts[(int.from_bytes(b[1:3],'little'),b[3])]+=1
  elif cid==0x18C1EFF3:
   idx[cid].add(int.from_bytes(b[:2],'little'));volts += [int.from_bytes(b[i:i+2],'little')*.001 for i in [2,4,6]]
  elif cid==0x18C2EFF3:
   idx[cid].add(int.from_bytes(b[:2],'little'));temps += [x-40 for x in b[2:]]
 S['logs'].append({'path':rel(f),'sha256':sha(f.read_bytes()),'lines':lines,'relevant_counts':{hex(i):cnt[i] for i in [0x18E3EFF3,0x18C1EFF3,0x18C2EFF3]},'count_values':[{'cells':c,'temps':t,'frames':n} for (c,t),n in sorted(counts.items())],'indices':{hex(k):sorted(v) for k,v in idx.items()},'voltage_range':[min(volts),max(volts)] if volts else None,'temperature_range':[min(temps),max(temps)] if temps else None})
 full[f.name]=f.read_bytes()
with zipfile.ZipFile(ROOT/'测试记录/复用帧实车抓包-20240701/rtms_dr_tmp.zip') as z:
 S['can_backup']=[{'name':Path(n).name,'same':z.read(n)==full[Path(n).name]} for n in z.namelist() if Path(n).name in full]
S['simulators']=[]
for f in sorted((ROOT/'测试记录/复用模拟测试-20240702').glob('*.can')):
 rows=[l.split(',') for l in f.read_text().splitlines() if l];bb=[bytes.fromhex(r[-1]) for r in rows];indices=[int.from_bytes(b[:2],'little') for b in bb]
 S['simulators'].append({'path':rel(f),'rows':len(rows),'indices':indices,'first_values_little_endian':[int.from_bytes(bb[0][i:i+2],'little')*.001 for i in [2,4,6]],'sequence_1_4_118':indices==list(range(1,119,3))})
S['pcap']=[]
for f in sorted(ROOT.rglob('*.cap')):
 b=f.read_bytes();e='<' if b[:4]==b'\xd4\xc3\xb2\xa1' else '>';link=struct.unpack_from(e+'I',b,20)[0];off=24;packets=[];roles={};payloads=defaultdict(list)
 while off<len(b):
  sec,usec,cap,orig=struct.unpack_from(e+'4I',b,off);pkt=b[off+16:off+16+cap];off+=16+cap
  shift={1:14,113:16,101:0}.get(link)
  if shift is None:raise ValueError('unknown link type')
  ip=pkt[shift:]
  if not ip or ip[0]>>4!=4 or ip[9]!=6:continue
  ih=(ip[0]&15)*4;tcp=ip[ih:];sport,dport,seq=struct.unpack_from('!HHI',tcp);flags=tcp[13];h=(tcp[12]>>4)*4;pay=tcp[h:];a=(ip[12:16],sport);c=(ip[16:20],dport)
  if flags&2 and not flags&16:roles[a]='device';roles[c]='remote'
  role=roles.get(a,'unknown')
  packets.append({'packet':len(packets)+1,'role':role,'flags':flags,'payload_bytes':len(pay)})
  if pay:payloads[(a,c)].append((seq,pay))
 streams=[]
 for (a,c),chunks in payloads.items():
  chunks.sort();data=bytearray();nextseq=chunks[0][0];gaps=0
  for seq,pay in chunks:
   if seq>nextseq:gaps+=1;break
   skip=max(0,nextseq-seq);data.extend(pay[skip:]);nextseq=max(nextseq,seq+len(pay))
  frames=[];pos=0
  while pos+25<=len(data):
   if data[pos:pos+2]!=b'##':pos+=1;continue
   n=int.from_bytes(data[pos+22:pos+24],'big');end=pos+25+n
   if end>len(data):break
   chk=0
   for v in data[pos+2:end-1]:chk^=v
   frames.append({'command':data[pos+2],'response':data[pos+3],'payload_length':n,'bcc_valid':chk==data[end-1]});pos=end
  streams.append({'role':roles.get(a,'unknown'),'bytes':len(data),'gaps':gaps,'frames':frames,'unparsed_bytes':len(data)-pos})
 S['pcap'].append({'path':rel(f),'sha256':sha(b),'linktype':link,'packets':len(packets),'control_packets':[p for p in packets if p['flags']&7],'payload_packets':[p for p in packets if p['payload_bytes']],'streams':streams})
OUT.write_text(json.dumps(S,ensure_ascii=False,indent=2)+'\n')
print('WROTE',OUT)
print('files:',S['inventory']['all'],'project:',S['inventory']['project'],'CAN lines:',sum(x['lines'] for x in S['logs']),'PCAP packets:',sum(x['packets'] for x in S['pcap']))
