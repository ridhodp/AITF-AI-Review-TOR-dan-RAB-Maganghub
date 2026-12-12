import ast
import json
import re
import uuid
from pathlib import Path

ROOT=Path(__file__).parent
PROJECT_ROOT=ROOT.parent
runtime=(ROOT/'notebook_v2/runtime.py').read_text()
core=(ROOT/'notebook_v2/core.py').read_text()

parts=re.split(r'^# %% (markdown|code)\n',runtime,flags=re.M)
cells=[]
for i in range(1,len(parts),2):
    kind,source=parts[i],parts[i+1]
    if kind=='markdown':
        source='\n'.join(line[2:] if line.startswith('# ') else ('' if line=='#' else line) for line in source.rstrip().splitlines())
    cells.append({'cell_type':kind,'id':uuid.uuid4().hex[:8],'metadata':{},'source':source.rstrip().splitlines(True),**({'execution_count':None,'outputs':[]} if kind=='code' else {})})
core_cell={'cell_type':'code','id':uuid.uuid4().hex[:8],'metadata':{},'execution_count':None,'outputs':[],'source':core.splitlines(True)}
cells.insert(4,core_cell)
for i,c in enumerate(cells):
    if c['cell_type']=='code':
        clean='\n'.join(x for x in ''.join(c['source']).splitlines() if not x.startswith('!'))
        ast.parse(clean,filename=f'cell-{i}')
ast.parse('\n'.join(line for line in runtime.splitlines() if not line.startswith('!')),filename='runtime-without-magics')
nb={'cells':cells,'metadata':{'kaggle':{'accelerator':'gpu','isGpuEnabled':True,'isInternetEnabled':True,'language':'python','sourceType':'notebook'},'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.11'}},'nbformat':4,'nbformat_minor':5}
out=PROJECT_ROOT/'notebooks'/'AITF_End_to_End_Kaggle_v2.ipynb'
out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(json.dumps(nb,ensure_ascii=False,indent=1));print(out,len(cells),'cells')
