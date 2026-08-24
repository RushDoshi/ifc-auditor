"""
ifc_parse.py — lightweight IFC4 STEP parser (no external libraries).
Good for small POC files. Exposes: parse(path) -> IfcModel with helpers.
"""
import re

class IfcModel:
    def __init__(self, txt):
        self.txt = txt
        self.ents = {}       # id -> (TYPE, [args])
        self._bytype = {}
        self._parse()

    def _parse(self):
        # join multi-line, then split on '#id = TYPE(args);'
        body = self.txt.split('DATA;',1)[-1].split('ENDSEC',1)[0]
        for m in re.finditer(r'#(\d+)\s*=\s*([A-Z0-9]+)\s*\((.*?)\)\s*;', body, re.S):
            eid=int(m.group(1)); typ=m.group(2); args=self._split(m.group(3))
            self.ents[eid]=(typ,args)
            self._bytype.setdefault(typ,[]).append(eid)

    @staticmethod
    def _split(s):
        out,depth,cur,inq=[],0,'',False
        for c in s:
            if c=="'": inq=not inq
            if not inq:
                if c=='(':depth+=1
                elif c==')':depth-=1
                elif c==',' and depth==0:
                    out.append(cur.strip());cur='';continue
            cur+=c
        if cur.strip()!='' : out.append(cur.strip())
        return out

    def by(self, typ):
        return [(i,)+self.ents[i] for i in self._bytype.get(typ,[])]

    def get(self, eid):
        return self.ents.get(eid)

    def refs(self, s):
        return [int(x) for x in re.findall(r'#(\d+)', s)]

_STEP_X2 = re.compile(r"\\X2\\((?:[0-9A-Fa-f]{4})+)\\X0\\")
_STEP_X4 = re.compile(r"\\X4\\((?:[0-9A-Fa-f]{8})+)\\X0\\")
_STEP_X1 = re.compile(r"\\X\\([0-9A-Fa-f]{2})")

def _decode_step_unicode(s):
    """STEP/ISO-10303-21 non-ASCII escapes: \\X2\\00FC\\X0\\ -> 'ü', etc."""
    if '\\X' not in s: return s
    s=_STEP_X2.sub(lambda m: ''.join(chr(int(m.group(1)[i:i+4],16)) for i in range(0,len(m.group(1)),4)), s)
    s=_STEP_X4.sub(lambda m: ''.join(chr(int(m.group(1)[i:i+8],16)) for i in range(0,len(m.group(1)),8)), s)
    s=_STEP_X1.sub(lambda m: chr(int(m.group(1),16)), s)
    return s

def sval(s):
    """value out of IFCLABEL('x') / .T. / number / '' """
    if s is None: return None
    q=re.search(r"'([^']*)'",s)
    if q is not None: return _decode_step_unicode(q.group(1)) if q.group(1)!='' else None
    b=re.search(r'\.([TF])\.',s)
    if b: return b.group(1)=='T'
    n=re.search(r'(-?\d+\.?\d*(?:E-?\d+)?)',s)
    if n:
        f=float(n.group(1)); return int(f) if f==int(f) else f
    return None

def header_info(txt):
    """Provenance from the standard STEP header (FILE_NAME) and IFCAPPLICATION —
    the file's own record of when/where it was authored. Distinct from the on-disk
    filename it may since have been renamed to; report both, never confuse them."""
    out={}
    fn=re.search(r"FILE_NAME\(([^;]*)\)\s*;", txt, re.S)
    if fn:
        parts=IfcModel._split(fn.group(1))
        if len(parts)>1: out['export_timestamp']=sval(parts[1])
        if len(parts)>5: out['export_tool']=sval(parts[5])
    app=re.search(r"IFCAPPLICATION\(([^;]*)\)\s*;", txt)
    if app:
        parts=IfcModel._split(app.group(1))
        if len(parts)>2: out['authoring_application']=sval(parts[2])
    return out

def parse(path):
    return IfcModel(open(path,encoding='utf-8',errors='ignore').read())

if __name__=='__main__':
    import sys
    m=parse(sys.argv[1])
    print("schema entities:",len(m.ents))
    for t,ids in sorted(m._bytype.items(), key=lambda kv:-len(kv[1]))[:12]:
        print(f"  {len(ids):3d}  {t}")
