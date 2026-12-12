# %% markdown
# # AITF End-to-End v2 — Hybrid Retrieval, Qwen, Strict Verifier
#
# Pilot empat kriteria: dokumen → extraction coverage → sentence-aware chunks →
# E5 + BM25/RRF/MMR → evidence windows → Qwen → strict quotation verifier → reports.
#
# **Semua keputusan adalah kandidat untuk review ROCAN.** `confidence` model tidak
# dikalibrasi. Referensi draft dan keterbatasan cakupan ditampilkan eksplisit.

# %% markdown
# ## 0. Kaggle setup
# Attach dataset `raissamarva/aitf-ugm-batch-2-pilot-data`; GPU T4; Internet On.

# %% code
!pip -q install -U "qdrant-client>=1.12,<2" "sentence-transformers>=3,<6" "transformers>=4.46,<5" "accelerate>=1,<2" "bitsandbytes>=0.44,<1" "pydantic>=2,<3" pypdf python-docx openpyxl pandas tqdm

# %% code
from __future__ import annotations
import gc, hashlib, html, importlib.metadata as im, json, math, random, re, time, zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from IPython.display import HTML, display
from tqdm.auto import tqdm
from pypdf import PdfReader
from docx import Document
from openpyxl import load_workbook

SEED=42
random.seed(SEED); np.random.seed(SEED); torch.manual_seed(SEED)
WORKDIR=Path('/kaggle/working/aitf-e2e-v2'); DATA_DIR=WORKDIR/'data'
WORKDIR.mkdir(parents=True,exist_ok=True); DATA_DIR.mkdir(parents=True,exist_ok=True)
DEVICE='cuda' if torch.cuda.is_available() else 'cpu'

@dataclass
class Config:
    fast_mode: bool=True
    run_llm: bool=True
    embed_model: str='intfloat/multilingual-e5-small'
    llm_model: str='Qwen/Qwen2.5-3B-Instruct'
    max_reference_pages: int|None=80
    chunk_words: int=180
    chunk_overlap: int=30
    candidates_k: int=50
    top_k: dict=field(default_factory=lambda:{'TOR':5,'RAB':6,'REFERENCE':6})
    rrf_k: int=60
    bm25_weight: float=.7
    mmr_lambda: float=.78
    evidence_chars: int=1200
    package_chars: int=14500
    max_new_tokens: int=650
    max_retries: int=1
    min_confidence: float=.6
    collection: str='aitf_pilot_v2'
CFG=Config()

CSS='''<style>.aitf{font:13px/1.5 system-ui;max-width:1100px}.card{border:1px solid #94a3b866;border-radius:10px;margin:12px 0;overflow:hidden}.head{background:#0f172a;color:white;padding:10px 14px}.body{padding:10px 14px}.badge{display:inline-block;color:#fff;padding:2px 8px;border-radius:12px;margin:2px;font-size:11px;font-weight:700}.ok{background:#15803d}.bad{background:#b91c1c}.warn{background:#b45309}.info{background:#1d4ed8}.muted{color:#64748b}.hit{border-left:4px solid #2563eb;background:#64748b12;padding:7px 10px;margin:6px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px}.kpi{border:1px solid #94a3b866;border-radius:8px;padding:8px}.kpi b{font-size:18px;display:block}table{border-collapse:collapse;width:100%}th,td{border-bottom:1px solid #94a3b844;padding:5px;text-align:left;vertical-align:top}</style>'''
REPORT=[CSS]
def esc(x): return html.escape('' if x is None else str(x))
def show(x,keep=True): display(HTML(x)); REPORT.append(x) if keep else None
def badge(x,k='info'): return f'<span class="badge {k}">{esc(x)}</span>'
def kpis(items): return '<div class="aitf grid">'+''.join(f'<div class="kpi"><b>{esc(v)}</b><span>{esc(k)}</span></div>' for k,v in items)+'</div>'
def table(df,n=80): return '<div class="aitf">'+df.head(n).fillna('').to_html(index=False,escape=True)+'</div>'
show(CSS,False); show(kpis([('device',DEVICE),('GPU',torch.cuda.get_device_name(0) if torch.cuda.is_available() else '-'),('seed',SEED)]),False)

# %% markdown
# ## 1. Dataset discovery and extraction coverage

# %% code
def safe_extract(zpath,dest):
    root=dest.resolve()
    with zipfile.ZipFile(zpath) as z:
        for member in z.infolist():
            target=(dest/member.filename).resolve()
            if root not in target.parents and target!=root: raise ValueError('Unsafe ZIP member: '+member.filename)
        z.extractall(dest)

def find_data_root():
    roots=list(Path('/kaggle/input').rglob('aitf-kaggle-pilot-data'))
    if roots:return roots[0]
    zips=list(Path('/kaggle/input').rglob('aitf-kaggle-pilot-data.zip'))
    if zips:
        safe_extract(zips[0],DATA_DIR)
        roots=list(DATA_DIR.rglob('aitf-kaggle-pilot-data'))
        return roots[0] if roots else DATA_DIR
    hits=list(Path('/kaggle/input').rglob('HASILv4MASK.pdf'))
    if hits:return hits[0].parents[1]
    raise FileNotFoundError('Pilot dataset tidak terpasang')

def dtype(path):
    s=path.as_posix().lower()
    if '/tor/' in s or 'hasilv4mask' in s:return 'TOR'
    if '/rab/' in s:return 'RAB'
    if 'checklist' in s:return 'CHECKLIST'
    if 'kepmen' in s:return 'KEPMEN'
    if 'rpjmn' in s or 'perpres nomor 12' in s:return 'RPJMN'
    if 'renstra' in s:return 'RENSTRA'
    if 'rkp' in s or '117-tahun-2025' in s:return 'RKP'
    if 'sbm' in s:return 'SBM'
    if 'akun standar' in s:return 'BAS'
    return 'REFERENCE'
def sid(*x):return hashlib.sha1('|'.join(map(str,x)).encode()).hexdigest()[:20]
def clean(s):return re.sub(r'\s+',' ',s or '').strip()

DATA_ROOT=find_data_root(); FILES=sorted(p for p in DATA_ROOT.rglob('*') if p.is_file() and not p.name.startswith('._'))
MANIFEST=[]; BLOCKS=[]
for path in tqdm(FILES,desc='extract'):
    typ=dtype(path); did=sid(path.relative_to(DATA_ROOT),typ); blocks=[]; info={}; error=None
    try:
        if path.suffix.lower()=='.pdf':
            reader=PdfReader(path); total=len(reader.pages)
            limit=total if typ in {'TOR','RAB'} or CFG.max_reference_pages is None else min(total,CFG.max_reference_pages)
            empty=0
            for page_no,page in enumerate(reader.pages[:limit],1):
                raw=page.extract_text() or ''; text=clean(raw)
                if len(text)>=20:blocks.append({'page':page_no,'section':None,'row':None,'text_raw':raw,'text':text})
                else:empty+=1
            info={'pages_total':total,'pages_read':limit,'pages_empty':empty,'coverage':round(limit/max(total,1),3)}
        elif path.suffix.lower()=='.docx':
            doc=Document(path); section='Document'
            for p in doc.paragraphs:
                raw=p.text; text=clean(raw)
                if not text:continue
                if 'heading' in (p.style.name or '').lower():section=text
                blocks.append({'page':None,'section':section,'row':None,'text_raw':raw,'text':text})
            for ti,t in enumerate(doc.tables,1):
                for ri,row in enumerate(t.rows,1):
                    raw=' | '.join(dict.fromkeys(clean(c.text) for c in row.cells if clean(c.text)))
                    if raw:blocks.append({'page':None,'section':f'Tabel {ti}','row':ri,'text_raw':raw,'text':raw})
            info={'coverage':1.0}
        elif path.suffix.lower()=='.xlsx':
            wb=load_workbook(path,read_only=True,data_only=True)
            for ws in wb.worksheets:
                for ri,row in enumerate(ws.iter_rows(values_only=True),1):
                    raw=' | '.join(clean(str(v)) for v in row if v not in (None,''))
                    if raw:blocks.append({'page':None,'section':ws.title,'row':ri,'text_raw':raw,'text':raw})
            info={'sheets':len(wb.worksheets),'coverage':1.0}
        else:continue
    except Exception as exc:error=f'{type(exc).__name__}: {exc}'
    authority='draft' if 'draft' in path.name.lower() else ('object' if typ in {'TOR','RAB'} else 'final')
    applicability='unknown' if typ in {'KEPMEN','RPJMN','RENSTRA','RKP','SBM','BAS','REFERENCE'} else 'confirmed'
    status='ERROR' if error else ('EMPTY_NEEDS_OCR' if not blocks else 'OK')
    MANIFEST.append({'document_id':did,'type':typ,'file':path.name,'authority':authority,'applicability':applicability,'blocks':len(blocks),'words':sum(len(x['text'].split()) for x in blocks),'status':status,'error':error,**info})
    for i,b in enumerate(blocks):BLOCKS.append({'block_id':sid(did,i),'document_id':did,'document_type':typ,'source_file':path.name,'authority':authority,'applicability':applicability,**b})
mdf=pd.DataFrame(MANIFEST)
show(kpis([('documents',len(MANIFEST)),('blocks',len(BLOCKS)),('words',int(mdf.words.sum())),('extraction issues',int((mdf.status!='OK').sum()))])); show(table(mdf.drop(columns=['document_id'])))

# %% markdown
# ## 2. Lineage-preserving chunks and explicit object scope

# %% code
CHUNKS=[]
for b in BLOCKS:
    for ci,text in enumerate(chunk_text(b['text'],CFG.chunk_words,CFG.chunk_overlap)):
        where=f"hal. {b['page']}" if b['page'] else f"{b['section'] or '-'} baris {b['row'] or '-'}"
        CHUNKS.append({**{k:b[k] for k in ('document_id','document_type','source_file','page','section','row','authority','applicability')},'chunk_id':sid(b['block_id'],ci),'source_block_id':b['block_id'],'chunk_index':ci,'text':text,'embed_text':f"passage: {b['document_type']} | {b['source_file']} | {where}\n{text}"})
OBJECT_IDS={m['document_id'] for m in MANIFEST if m['type'] in {'TOR','RAB'}}
assert len([m for m in MANIFEST if m['type']=='TOR'])==1 and len([m for m in MANIFEST if m['type']=='RAB'])==1,'Pilot requires exactly one TOR/RAB pair'
show(kpis([('chunks',len(CHUNKS)),('selected object documents',len(OBJECT_IDS))])); show(table(pd.DataFrame(CHUNKS).groupby('document_type').size().rename('chunks').reset_index()))

# %% markdown
# ## 3. Dense E5 and lexical BM25 index

# %% code
from sentence_transformers import SentenceTransformer
from qdrant_client import QdrantClient,models
embedder=SentenceTransformer(CFG.embed_model,device=DEVICE)
VECTORS=embedder.encode([c['embed_text'] for c in CHUNKS],batch_size=64,normalize_embeddings=True,show_progress_bar=True).astype('float32')
qdrant=QdrantClient(':memory:'); qdrant.create_collection(CFG.collection,vectors_config=models.VectorParams(size=VECTORS.shape[1],distance=models.Distance.COSINE))
for s in range(0,len(CHUNKS),128):
    qdrant.upsert(CFG.collection,[models.PointStruct(id=i,vector=VECTORS[i].tolist(),payload={'document_type':CHUNKS[i]['document_type'],'document_id':CHUNKS[i]['document_id'],'applicability':CHUNKS[i]['applicability']}) for i in range(s,min(s+128,len(CHUNKS)))],wait=True)
STOP=set('yang dan di ke dari untuk pada dengan dalam atau adalah ini itu serta oleh sebagai'.split())
def tok(s):return [x for x in re.findall(r'[a-z0-9]+',s.lower()) if len(x)>1 and x not in STOP]
class BM25:
    def __init__(self,texts,k1=1.5,b=.75):
        self.docs=[Counter(tok(x)) for x in texts]; self.dl=np.array([sum(d.values()) for d in self.docs],float); self.avg=self.dl.mean() or 1; self.k1=k1;self.b=b;df=Counter()
        for d in self.docs:df.update(d)
        self.idf={t:math.log(1+(len(self.docs)-n+.5)/(n+.5)) for t,n in df.items()};self.inv=defaultdict(list)
        for i,d in enumerate(self.docs):
            for t,f in d.items():self.inv[t].append((i,f))
    def score(self,q):
        out=np.zeros(len(self.docs))
        for t in set(tok(q)):
            for i,f in self.inv.get(t,[]):out[i]+=self.idf[t]*f*(self.k1+1)/(f+self.k1*(1-self.b+self.b*self.dl[i]/self.avg))
        return out
bm25=BM25([c['text'] for c in CHUNKS])
show(kpis([('vectors',qdrant.count(CFG.collection).count),('dimensions',VECTORS.shape[1]),('BM25 vocabulary',len(bm25.idf))]))

# %% markdown
# ## 4. Checklist-derived criteria and hybrid retrieval ablation

# %% code
CRITERIA=[
 {'id':'II.A.1','question':'Apakah RO selaras dengan PN/RPJMN/RKP/PKPN/Renstra atau direktif?','required_roles':['TOR'],'channels':{'TOR':['keterkaitan rincian output sasaran kegiatan prioritas nasional RPJMN RKP Renstra'],'REFERENCE':['keterkaitan rincian output prioritas nasional sasaran strategis']}},
 {'id':'II.B.1','question':'Apakah Output dan Sasaran Kegiatan berkaitan logis dengan kinerja di atasnya?','required_roles':['TOR'],'channels':{'TOR':['output sasaran kegiatan indikator kinerja program kerangka logis'],'REFERENCE':['hubungan output sasaran kegiatan kinerja di atasnya kerangka logis']}},
 {'id':'II.C.2','question':'Apakah TOR menjelaskan risiko program dan strategi mitigasinya?','required_roles':['TOR'],'channels':{'TOR':['manajemen risiko nama risiko strategi antisipasi mitigasi sumber daya jangka waktu'],'REFERENCE':['identifikasi kejadian kondisi faktor risiko pencapaian rincian output strategi mitigasi']}},
 {'id':'IV.A.1','question':'Apakah RAB menjelaskan kebutuhan anggaran dari TOR?','required_roles':['TOR','RAB'],'channels':{'TOR':['tahapan kegiatan sumber daya kebutuhan anggaran rincian biaya'],'RAB':['rincian biaya komponen volume harga satuan jumlah anggaran kegiatan'],'REFERENCE':['rincian biaya komponen menggambarkan TOR kelayakan anggaran']}},
]
def rubric(cid):
    pat=re.compile(r'(^|\|\s*)'+re.escape(cid)+r'\s*\|')
    for b in BLOCKS:
        if b['document_type']=='CHECKLIST' and pat.search(b['text']):return b['text'][pat.search(b['text']).start():].lstrip('| ').strip()
def eligible_indices(role):
    types=[role] if role in {'TOR','RAB'} else ['KEPMEN','RPJMN','RENSTRA','RKP','SBM','BAS','REFERENCE']
    return [i for i,c in enumerate(CHUNKS) if source_eligible(c,types,OBJECT_IDS)]
def dense_filter(role):
    types=[role] if role in {'TOR','RAB'} else ['KEPMEN','RPJMN','RENSTRA','RKP','SBM','BAS','REFERENCE']
    must=[models.FieldCondition(key='document_type',match=models.MatchAny(any=types))]
    if role in {'TOR','RAB'}:must.append(models.FieldCondition(key='document_id',match=models.MatchAny(any=sorted(OBJECT_IDS))))
    return models.Filter(must=must,must_not=[models.FieldCondition(key='applicability',match=models.MatchValue(value='inapplicable'))])
def qdrant_search(vector,role):
    kwargs={'query_filter':dense_filter(role),'limit':CFG.candidates_k,'with_payload':False}
    if hasattr(qdrant,'query_points'):return qdrant.query_points(CFG.collection,query=vector.tolist(),**kwargs).points
    return qdrant.search(CFG.collection,query_vector=vector.tolist(),**kwargs)
def dense_rank(queries,role,allowed):
    qv=embedder.encode(['query: '+q for q in queries],normalize_embeddings=True).astype('float32')
    fused=defaultdict(float); scores=defaultdict(float)
    for vector in qv:
        for rank,hit in enumerate(qdrant_search(vector,role),1):
            i=int(hit.id)
            if i in allowed:
                fused[i]+=1/(CFG.rrf_k+rank);scores[i]=max(scores[i],float(hit.score))
    ranked=sorted(fused,key=fused.get,reverse=True)[:CFG.candidates_k]
    return [(i,scores[i]) for i in ranked],qv
def retrieve(queries,role,mode):
    allowed=eligible_indices(role); dense,qv=dense_rank(queries,role,set(allowed)); fused=defaultdict(float)
    for r,(i,_) in enumerate(dense,1):fused[i]+=1/(CFG.rrf_k+r)
    if mode!='dense':
        mask=np.zeros(len(CHUNKS),bool);mask[allowed]=True
        for q in queries:
            scores=np.where(mask,bm25.score(q),0)
            for r,i in enumerate([i for i in np.argsort(-scores)[:CFG.candidates_k] if scores[i]>0],1):fused[int(i)]+=CFG.bm25_weight/(CFG.rrf_k+r)
    ranked=sorted(fused,key=fused.get,reverse=True)[:CFG.candidates_k]; rel=np.array([fused[i] for i in ranked]);rel/=rel.max() or 1
    selected=[]
    while ranked and len(selected)<CFG.top_k[role]:
        if mode!='hybrid_mmr' or not selected:j=int(np.argmax(rel))
        else:j=int(np.argmax([CFG.mmr_lambda*rel[x]-(1-CFG.mmr_lambda)*max(float(VECTORS[i]@VECTORS[s]) for s in selected) for x,i in enumerate(ranked)]))
        selected.append(ranked.pop(j));rel=np.delete(rel,j)
    out=[]
    for rank,i in enumerate(selected,1):
        c=CHUNKS[i]; score=float((VECTORS[i]@qv.T).max())
        out.append({**{k:c[k] for k in ('chunk_id','document_id','document_type','source_file','page','section','row','authority','applicability','text')},'rank':rank,'role':role,'score':round(score,4),'rrf':round(fused[i],6)})
    return out

ABLATION=[]; RETRIEVAL=[]
for crit in tqdm(CRITERIA,desc='retrieve'):
    rub=rubric(crit['id']); final={}
    for mode in ('dense','hybrid','hybrid_mmr'):
        started=time.perf_counter(); signatures=[]
        for role,queries0 in crit['channels'].items():
            queries=[crit['question'],*queries0]+([rub] if rub else []); hits=retrieve(queries,role,mode);signatures.extend(h['chunk_id'] for h in hits)
            if mode=='hybrid_mmr':final[role]=hits
        ABLATION.append({'criterion_id':crit['id'],'mode':mode,'latency_ms':round((time.perf_counter()-started)*1000),'top_ids':' '.join(signatures),'recall_at_k':None,'mrr':None,'quality_note':'UNMEASURED_NO_RELEVANCE_LABELS'})
    for role,hits in final.items():
        for n,h in enumerate(hits,1):h['evidence_id']=('REF' if role=='REFERENCE' else role)+str(n)
    RETRIEVAL.append({'case_id':'PILOT-'+crit['id'],'criterion':{**crit,'rubric':rub},'channels':final})
show(kpis([('criteria',len(RETRIEVAL)),('evidence hits',sum(len(x) for r in RETRIEVAL for x in r['channels'].values())),('quality labels',0)]));show(table(pd.DataFrame(ABLATION)))

# %% markdown
# ## 5. Evidence inspection and token-budgeted packages

# %% code
def render_retrieval():
    out=['<div class="aitf">']
    for case in RETRIEVAL:
        c=case['criterion'];out.append(f'<div class="card"><div class="head"><b>{esc(c["id"])}</b> {esc(c["question"])}</div><div class="body"><p><b>Rubrik:</b> {esc(c["rubric"])}</p>')
        for role,hits in case['channels'].items():
            out.append(f'<details open><summary><b>{role}</b> Top-{len(hits)}</summary>')
            for h in hits:
                loc=f"hal. {h['page']}" if h['page'] else f"{h['section']} baris {h['row']}"
                out.append(f'<div class="hit"><b>{h["evidence_id"]}</b> · {esc(h["source_file"])} · {esc(loc)} · cosine {h["score"]:.3f} · RRF {h["rrf"]:.5f}<br>{esc(evidence_window(h["text"],c["question"]+" "+(c["rubric"] or ""),500)["text"])}</div>')
            out.append('</details>')
        out.append('</div></div>')
    return ''.join(out)+'</div>'
show(render_retrieval())

PACKAGES=[]
coverage_warnings=[]
if any(m.get('coverage',1)<1 for m in MANIFEST if m['type'] not in {'TOR','RAB','CHECKLIST'}):coverage_warnings.append('REFERENCE_PAGES_CAPPED')
if any(m['status']!='OK' for m in MANIFEST):coverage_warnings.append('EXTRACTION_INCOMPLETE')
for case in RETRIEVAL:
    evidence=[];used=0;query=case['criterion']['question']+' '+(case['criterion']['rubric'] or '')
    for role,hits in case['channels'].items():
        for h in hits:
            window=evidence_window(h['text'],query,CFG.evidence_chars)
            if used+len(window['text'])>CFG.package_chars:continue
            used+=len(window['text'])
            evidence.append({k:h[k] for k in ('evidence_id','role','document_id','document_type','source_file','page','section','row','authority','applicability','score')}|window)
    PACKAGES.append({'case_id':case['case_id'],'criterion':{k:case['criterion'][k] for k in ('id','question','required_roles','rubric')},'coverage_warnings':coverage_warnings,'evidence':evidence})
show(table(pd.DataFrame([{'case_id':p['case_id'],'evidence':len(p['evidence']),'characters':sum(len(e['text']) for e in p['evidence']),'warnings':','.join(p['coverage_warnings'])} for p in PACKAGES])))

# %% markdown
# ## 6. Qwen structured analysis

# %% code
SYSTEM='''Anda asisten reviu TOR/RAB. Nilai satu kriteria hanya dari evidence. PASS atau NOT_PASS wajib memakai kutipan persis dari setiap channel objek yang diwajibkan. INSUFFICIENT_EVIDENCE bila evidence belum cukup. Referensi draft atau applicability unknown bukan aturan final yang pasti. Jangan mengarang. Gunakan Bahasa Indonesia. confidence adalah keyakinan model, bukan probabilitas terkalibrasi.'''
def user_prompt(pkg):
    lines=[f"CASE {pkg['case_id']}",f"CRITERION {pkg['criterion']['id']}: {pkg['criterion']['question']}",f"RUBRIC: {pkg['criterion']['rubric']}",f"REQUIRED OBJECT CHANNELS: {pkg['criterion']['required_roles']}",f"COVERAGE WARNINGS: {pkg['coverage_warnings']}",'EVIDENCE:']
    for e in pkg['evidence']:
        loc=f"hal. {e['page']}" if e['page'] else f"{e['section']} baris {e['row']}"
        lines.append(f"[{e['evidence_id']}] role={e['role']} type={e['document_type']} source={e['source_file']} location={loc} authority={e['authority']} applicability={e['applicability']}\n{e['text']}")
    lines.append(strict_json_instruction(pkg['case_id'],pkg['criterion']['id'],[e['evidence_id'] for e in pkg['evidence']]))
    return '\n\n'.join(lines)
LLM_READY=False;LLM_NOTE='disabled'
if CFG.run_llm:
    try:
        from transformers import AutoTokenizer,AutoModelForCausalLM,BitsAndBytesConfig
        tokenizer=AutoTokenizer.from_pretrained(CFG.llm_model)
        kwargs={'device_map':'auto','dtype':torch.float16 if torch.cuda.is_available() else torch.float32}
        if torch.cuda.is_available():kwargs['quantization_config']=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_compute_dtype=torch.float16,bnb_4bit_quant_type='nf4')
        llm=AutoModelForCausalLM.from_pretrained(CFG.llm_model,**kwargs);llm.eval();LLM_READY=True;LLM_NOTE='loaded'
    except Exception as exc:LLM_NOTE=f'{type(exc).__name__}: {exc}'
print('LLM:',LLM_READY,LLM_NOTE)
def generate(pkg,hint=None):
    prompt=user_prompt(pkg)+(('\n\nVALIDATOR FEEDBACK: '+hint) if hint else '')
    rendered=tokenizer.apply_chat_template([{'role':'system','content':SYSTEM},{'role':'user','content':prompt}],tokenize=False,add_generation_prompt=True)+'{'
    inp=tokenizer([rendered],return_tensors='pt').to(llm.device)
    with torch.inference_mode():out=llm.generate(**inp,max_new_tokens=CFG.max_new_tokens,do_sample=False,pad_token_id=tokenizer.eos_token_id)
    return complete_prefilled_json(tokenizer.decode(out[0][inp.input_ids.shape[1]:],skip_special_tokens=True)),int(inp.input_ids.shape[1])

# %% markdown
# ## 7. Evaluation, strict verification, full outputs

# %% code
RESULTS=[]
for pkg in tqdm(PACKAGES,desc='evaluate'):
    if LLM_READY:run=run_attempts(pkg,generate,CFG.max_retries)
    else:
        result={'status':'MODEL_LOAD_FAILED','reason':LLM_NOTE};ver={'valid':False,'errors':['MODEL_LOAD_FAILED'],'warnings':[],'quote_checks':[],'quotes_grounded':'0/0'}
        run={'result':result,'verification':ver,'raw_output':'','n_input_tokens':0,'attempts':[]}
    run['final']=finalize(run['result'],run['verification']);run['package']=pkg;RESULTS.append(run)
def render_result(run):
    r,v,f=run['result'],run['verification'],run['final']; kind='ok' if f['final_status']=='PASS' else ('bad' if f['final_status'] in {'NOT_PASS','VERIFICATION_FAILED','MODEL_ERROR','MODEL_LOAD_FAILED'} else 'warn')
    q=''.join(f'<blockquote>“{esc(x["quote"])}” — {esc(x["evidence_id"])} {badge("exact" if x["grounded"] else "rejected","ok" if x["grounded"] else "bad")}</blockquote>' for x in v.get('quote_checks',[]))
    return f'''<div class="aitf card"><div class="head"><b>{esc(run['package']['criterion']['id'])}</b> {badge(f['final_status'],kind)} {badge('candidate—human review required','warn')}</div><div class="body"><p><b>Analysis:</b> {esc(r.get('analysis'))}</p><p><b>Reason:</b> {esc(r.get('reason'))}</p><p><b>Recommendation:</b> {esc(r.get('recommendation'))}</p>{q}<p><b>Verifier:</b> {esc(v.get('errors'))} {esc(v.get('warnings'))}; grounded {esc(v.get('quotes_grounded'))}</p><details><summary>Raw attempts ({len(run['attempts'])})</summary><pre>{esc(json.dumps(run['attempts'],ensure_ascii=False,indent=2))}</pre></details></div></div>'''
dist=Counter(x['final']['final_status'] for x in RESULTS);show(kpis([('cases',len(RESULTS)),('valid',sum(x['verification']['valid'] for x in RESULTS)),('human review',len(RESULTS)),*dist.items()]))
for x in RESULTS:show(render_result(x))

# %% markdown
# ## 8. Export audit bundle

# %% code
def write_jsonl(name,rows):
    with (WORKDIR/name).open('w',encoding='utf-8') as f:
        for row in rows:f.write(json.dumps(row,ensure_ascii=False,default=str)+'\n')
for name,rows in [('document_manifest.jsonl',MANIFEST),('extracted_blocks.jsonl',BLOCKS),('chunks.jsonl',CHUNKS),('retrieval_results.jsonl',RETRIEVAL),('retrieval_ablation.jsonl',ABLATION),('evidence_packages.jsonl',PACKAGES),('evaluation_results.jsonl',RESULTS)]:write_jsonl(name,rows)
summary=pd.DataFrame([{'case_id':x['package']['case_id'],'criterion_id':x['package']['criterion']['id'],'model_status':x['result'].get('status'),'final_status':x['final']['final_status'],'candidate_only':True,'needs_review':True,'confidence_uncalibrated':x['result'].get('confidence'),'verifier_valid':x['verification']['valid'],'errors':','.join(x['verification']['errors']),'warnings':','.join(x['verification']['warnings']),'reason':x['result'].get('reason'),'recommendation':x['result'].get('recommendation'),'input_tokens':x['n_input_tokens']} for x in RESULTS]);summary.to_csv(WORKDIR/'summary.csv',index=False)
evidence=pd.DataFrame([{'case_id':p['case_id'],**e} for p in PACKAGES for e in p['evidence']])
with pd.ExcelWriter(WORKDIR/'results.xlsx',engine='openpyxl') as w:summary.to_excel(w,sheet_name='summary',index=False);evidence.to_excel(w,sheet_name='evidence',index=False);mdf.to_excel(w,sheet_name='manifest',index=False);pd.DataFrame(ABLATION).to_excel(w,sheet_name='retrieval_ablation',index=False)
config={'created_utc':datetime.now(timezone.utc).isoformat(),'config':asdict(CFG),'llm_ready':LLM_READY,'llm_note':LLM_NOTE,'quality_claim':'UNMEASURED_NO_RELEVANCE_LABELS','versions':{p:(im.version(p) if p!='torch' else torch.__version__) for p in ('qdrant-client','sentence-transformers','transformers','torch')}}
(WORKDIR/'run_config.json').write_text(json.dumps(config,indent=2,default=str),encoding='utf-8')
(WORKDIR/'report.html').write_text('<!doctype html><meta charset="utf-8"><title>AITF v2</title><main style="max-width:1100px;margin:auto">'+''.join(REPORT)+'</main>',encoding='utf-8')
zpath=WORKDIR/'aitf-v2-artifacts.zip'
with zipfile.ZipFile(zpath,'w',zipfile.ZIP_DEFLATED) as z:
    for p in WORKDIR.iterdir():
        if p.is_file() and p!=zpath:z.write(p,p.name)
show(table(pd.DataFrame([{'file':p.name,'KB':round(p.stat().st_size/1024,1)} for p in WORKDIR.iterdir() if p.is_file()])),False);show(table(summary),False)

# %% markdown
# ## Interpretation
# - Retrieval quality remains **unmeasured** until relevance labels exist; ablation currently compares rank composition and latency only.
# - `VERIFICATION_FAILED` is a technical validation outcome, not document insufficiency.
# - `INSUFFICIENT_EVIDENCE` is a model candidate indicating insufficient retrieved evidence.
# - Exact quote validation establishes provenance only, not whether the reasoning is logically correct.
# - Arithmetic, SBM rates and BAS account validity require deterministic structured checks.
