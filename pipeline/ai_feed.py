"""Build only the AI RSS feed from reviewed, GUID-keyed content.

No network requests or collection; unrelated news feeds are untouched.
"""
from __future__ import annotations
import argparse
import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse

ATOM='http://www.w3.org/2005/Atom'
CONTENT='http://purl.org/rss/1.0/modules/content/'
ET.register_namespace('atom',ATOM)
ET.register_namespace('content',CONTENT)
SELF='https://raw.githubusercontent.com/ulricaHlz/ge-neican/main/ai-feed.xml'

def inline(value):
    escaped=html.escape(value)
    def link(m):
        label,url=m.groups()
        if urlparse(html.unescape(url)).scheme!='https':
            raise ValueError('Only HTTPS source links are allowed')
        return '<a href="'+url+'">'+label+'</a>'
    escaped=re.sub(r'\[([^\]]+)\]\((https://[^\s)]+)\)',link,escaped)
    escaped=re.sub(r'`([^`]+)`',r'<code>\1</code>',escaped)
    return escaped

def render_formula(formula):
    url=formula['image_url']
    prefix='https://raw.githubusercontent.com/ulricaHlz/ge-neican/main/assets/ai/math/'
    if not url.startswith(prefix) or not re.fullmatch(r'[a-z0-9-]+\.png',url[len(prefix):]):
        raise ValueError('Formula image must be a versioned repository PNG')
    fallback=html.escape(formula['fallback'],quote=True)
    width=int(formula['width'])
    if not 1<=width<=600:raise ValueError('Invalid formula width')
    return ('<div><p><img src="'+html.escape(url,quote=True)+'" alt="'+fallback+'" width="'+str(width)+'" style="max-width:100%;height:auto;background:#fff;" /></p>'
            '<p><strong>文字版：</strong>'+fallback+'</p></div>')

def render_markdown(text,formulas=None):
    """Render the deliberately small editorial subset, without raw HTML or JS."""
    lines=text.strip().splitlines()
    out=[];i=0
    formula_map={f['id']:f for f in (formulas or [])}
    while i<len(lines):
        s=lines[i].strip()
        if not s:i+=1;continue
        if s.startswith(':::formula '):
            key=s.removeprefix(':::formula ')
            if key not in formula_map:raise ValueError('Undefined formula: '+key)
            out.append(render_formula(formula_map[key]));i+=1;continue
        if s.startswith('## '):
            out.append('<h3>'+inline(s[3:])+'</h3>');i+=1;continue
        if s.startswith('|'):
            rows=[]
            while i<len(lines) and lines[i].strip().startswith('|'):
                rows.append([v.strip() for v in lines[i].strip().strip('|').split('|')]);i+=1
            if len(rows)<2 or not all(re.fullmatch(r':?-+:?',v) for v in rows[1]):
                raise ValueError('Malformed Markdown table')
            out.append('<table><thead><tr>'+''.join('<th>'+inline(c)+'</th>' for c in rows[0])+'</tr></thead><tbody>')
            for row in rows[2:]:
                if len(row)!=len(rows[0]):raise ValueError('Table width differs')
                out.append('<tr>'+''.join('<td>'+inline(c)+'</td>' for c in row)+'</tr>')
            out.append('</tbody></table>');continue
        if re.match(r'(?:\d+\. |\- )',s):
            ordered=bool(re.match(r'\d+\. ',s));tag='ol' if ordered else 'ul'
            out.append('<'+tag+'>')
            pattern=r'\d+\. ' if ordered else r'\- '
            while i<len(lines) and re.match(pattern,lines[i].strip()):
                out.append('<li>'+inline(re.sub('^'+pattern,'',lines[i].strip()))+'</li>');i+=1
            out.append('</'+tag+'>');continue
        para=[s];i+=1
        while i<len(lines) and lines[i].strip() and not re.match(r'(?:## |\||\d+\. |\- |:::formula )',lines[i].strip()):
            para.append(lines[i].strip());i+=1
        out.append('<p>'+inline(' '.join(para))+'</p>')
    return ''.join(out)

def article_html(record):
    # Retain an independently authored published revision without interpreting
    # its HTML as Markdown or silently reverting it to an older source body.
    published=record.get('published_body')
    if published is not None:
        raw=published['html']
        if not published.get('provenance') or hashlib.sha256(raw.encode()).hexdigest()!=published.get('sha256'):
            raise ValueError('Published body hash/provenance mismatch')
        if re.search(r'<\s*(script|iframe|object|embed|form)\b|\bon\w+\s*=|javascript\s*:',raw,re.I):
            raise ValueError('Unsafe published body HTML')
        document=ET.fromstring('<article>'+raw+'</article>')
        for node in document.iter():
            if node.tag=='a' and urlparse(node.get('href','')).scheme!='https':
                raise ValueError('Published source links must use HTTPS')
            if node.tag=='img' and not node.get('src','').startswith('https://raw.githubusercontent.com/ulricaHlz/ge-neican/main/assets/ai/math/'):
                raise ValueError('Published formula images must remain in the versioned repository')
        return raw
    pieces=['<p>'+inline(record['metadata'])+'</p>',render_markdown(record['body'],record.get('formulas')),'<h3>原始资料与核对位置</h3><ul>']
    for src in record['sources']:
        if urlparse(src['url']).scheme!='https':raise ValueError('Source must use HTTPS')
        pieces.append('<li><a href="'+html.escape(src['url'],quote=True)+'">'+html.escape(src['url'])+'</a> — '+inline(src['locator'])+'</li>')
    pieces.extend(['</ul>','<p>内容修订：'+record['updated']+'。原文报告、本文解释与待验证推演在正文中分别说明。</p>'])
    return ''.join(pieces)

def validate_records(data):
    records=data['items'];guids=[r['guid'] for r in records]
    if len(guids)!=len(set(guids)):raise ValueError('Duplicate GUID')
    ids=[r['id'] for r in records]
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate record ID')
    fingerprints=set();titles=set()
    for r in records:
        if r['title'] in titles:raise ValueError('Duplicate title')
        titles.add(r['title'])
        digest=hashlib.sha256(re.sub(r'\s+','',r['body']).encode()).hexdigest()
        if digest in fingerprints:raise ValueError('Duplicate article body')
        fingerprints.add(digest)
        if len(r['body'])<400:raise ValueError('Article lacks substantive explanation: '+r['id'])
        minimum=3 if r['type']=='evolution' else 4
        if len(re.findall(r'^## ',r['body'],re.M))<minimum:raise ValueError('Article lacks explanation structure')
        if not r['sources']:raise ValueError('Missing primary sources')
        if re.search(r'\$|\\(?:frac|sum|math|theta|pi)|\[\[',r['body']):
            raise ValueError('Unrendered math or Obsidian syntax in public body')
    previous=data.get('preserved_items',{})
    current={r['guid']:r for r in records}
    for guid,prior in previous.items():
        if guid not in current:raise ValueError('Existing GUID removed')
        for k in ('link','pubDate','isPermaLink'):
            if current[guid][k]!=prior[k]:raise ValueError('Stable metadata changed: '+guid+' '+k)

def build(data):
    validate_records(data)
    root=ET.Element('rss',{'version':'2.0'});ch=ET.SubElement(root,'channel')
    for tag,value in [('title','AI 技术深度资讯'),('link','https://github.com/ulricaHlz/ge-neican'),('description','AI技术事件、机制解释、证据分析、技术知识与论文精选。'),('language','zh-cn')]:ET.SubElement(ch,tag).text=value
    ET.SubElement(ch,'{'+ATOM+'}link',{'href':SELF,'rel':'self','type':'application/rss+xml'})
    for r in data['items']:
        item=ET.SubElement(ch,'item')
        for tag in ('title','link'):ET.SubElement(item,tag).text=r[tag]
        ET.SubElement(item,'guid',{'isPermaLink':r['isPermaLink']}).text=r['guid']
        ET.SubElement(item,'pubDate').text=r['pubDate']
        for category in r['categories']:ET.SubElement(item,'category').text=category
        body=article_html(r)
        ET.SubElement(item,'description').text=body
        ET.SubElement(item,'{'+CONTENT+'}encoded').text=body
    # Preserve independently published concurrent additions from an explicit,
    # immutable source snapshot. This is migration provenance, not a new review.
    identities={r['guid'] for r in data['items']}
    extensions=[]
    for extension in data.get('published_extensions',[]):
        raw=extension['xml']
        if not extension.get('provenance') or hashlib.sha256(raw.encode()).hexdigest()!=extension.get('sha256'):
            raise ValueError('Published extension hash/provenance mismatch')
        wrapper=ET.fromstring('<root xmlns:content="'+CONTENT+'">'+raw+'</root>')
        if len(wrapper)!=1:raise ValueError('Malformed published extension')
        item=wrapper[0]
        if item.tag!='item' or not all(item.findtext(k) for k in ('title','guid','link','pubDate','description')):
            raise ValueError('Malformed published extension')
        guid=item.findtext('guid')
        if guid in identities:raise ValueError('Duplicate GUID')
        identities.add(guid)
        if urlparse(item.findtext('link')).scheme!='https':raise ValueError('Extension link must use HTTPS')
        description=item.findtext('description')
        encoded=item.findtext('{'+CONTENT+'}encoded')
        if encoded is not None and encoded!=description:raise ValueError('Extension HTML fields differ')
        if re.search(r'<\s*(script|iframe|object|embed|form)\b|\bon\w+\s*=|javascript\s*:',description,re.I):
            raise ValueError('Unsafe extension HTML')
        extensions.append(raw.encode('utf-8'))
    output=ET.tostring(root,encoding='utf-8',xml_declaration=True)+b'\n'
    return output.replace(b'</channel></rss>',b''.join(extensions)+b'</channel></rss>',1)

def main():
    p=argparse.ArgumentParser();p.add_argument('--data',default='data/ai/reports.json');p.add_argument('--output',default='ai-feed.xml');p.add_argument('--check',action='store_true');args=p.parse_args()
    data=json.loads(Path(args.data).read_text());out=build(data)
    if args.check:
        if Path(args.output).read_bytes()!=out:raise SystemExit('AI feed differs from reviewed source; rebuild before publishing')
        print('AI feed matches reviewed source; '+str(len(data['items']))+' unique records')
    else:Path(args.output).write_bytes(out)

if __name__=='__main__':main()
