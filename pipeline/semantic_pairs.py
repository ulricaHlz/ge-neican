"""Cross-language retrieval suggestions, never automatic factual merges."""
import json
from pathlib import Path
from datetime import datetime
import numpy as np
from sentence_transformers import SentenceTransformer
from collector import parse_date
ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/'pilot-output'
def main():
    rows=json.loads((OUT/'recent.json').read_text())
    model=SentenceTransformer('intfloat/multilingual-e5-small',device='cpu')
    vectors=model.encode(['query: '+x['title']+' '+x.get('summary','')[:700] for x in rows],normalize_embeddings=True,batch_size=32)
    scores=vectors@vectors.T
    pairs=[]
    for i,x in enumerate(rows):
        for j in np.argsort(scores[i])[::-1]:
            j=int(j)
            if j<=i or scores[i,j]<0.83: continue
            y=rows[j]
            if x['source_id']==y['source_id']:continue
            d,e=parse_date(x['published']),parse_date(y['published'])
            if not d or not e or abs((d-e).total_seconds())>72*3600:continue
            pairs.append({'a':x['id'],'b':y['id'],'similarity':round(float(scores[i,j]),4),'titles':[x['title'],y['title']],'relation':'pending_review'})
    pairs.sort(key=lambda p:-p['similarity'])
    (OUT/'semantic-pairs.json').write_text(json.dumps(pairs,ensure_ascii=False,indent=2))
    print('SEMANTIC_REPORT',json.dumps({'articles':len(rows),'suggested_pairs':len(pairs),'automatic_merges':0}))
if __name__=='__main__':main()
