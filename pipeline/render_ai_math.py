"""Optional authoring utility; RSS readers need neither LaTeX nor JavaScript.

Requires matplotlib. The RSS builder itself uses only the standard library.
"""
import argparse
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',default='.')
    args=parser.parse_args();root=Path(args.root)
    data=json.loads((root/'data/ai/reports.json').read_text())
    panels={f['id']:f for r in data['items'] for f in r.get('formulas',[])}
    for f in panels.values():
        lines=f['latex']
        fig=plt.figure(figsize=(4.2,.42*len(lines)+.22),dpi=220,facecolor='white')
        for j,line in enumerate(lines):
            fig.text(.035,1-(j+.73)/(len(lines)+.45),'$'+line+'$',fontsize=15,color='#172334',va='center')
        path=root/f['image_path'];path.parent.mkdir(parents=True,exist_ok=True)
        fig.savefig(path,bbox_inches='tight',pad_inches=.14,facecolor='white',metadata={'Software':'AI feed formula renderer'})
        plt.close(fig)
    print('Rendered',len(panels),'formula panels')

if __name__=='__main__':main()
