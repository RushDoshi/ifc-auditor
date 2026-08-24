"""
extract.py — universal element + property + geometry extractor.
Auto-detects doors, spaces, walls, windows, curtain walls, plates, sanitary
terminals, beams, columns, flow segments, slabs, roofs, stairs, railings,
footings, members, coverings, furnishings, and meshes.
Writes model.json (geometry for viewer) + facts.json (properties for rules).
Usage: python3 extract.py <file.ifc>
"""
import sys, os, json, re, math
from ifc_parse import parse, sval, header_info

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, 'reconfigure'): _stream.reconfigure(encoding='utf-8', errors='replace')

def build_prop_index(m):
    """element id -> {propName: value} via IFCRELDEFINESBYPROPERTIES."""
    idx={}
    for eid,typ,a in m.by('IFCRELDEFINESBYPROPERTIES'):
        related=m.refs(a[4]); pset_id=m.refs(a[5])
        if not pset_id: continue
        ps=m.get(pset_id[0])
        if not ps: continue
        prop_ids=m.refs(ps[1][-1])
        d={}
        for pid in prop_ids:
            p=m.get(pid)
            if not p or p[0]!='IFCPROPERTYSINGLEVALUE': continue
            name=sval(p[1][0]); val=sval(p[1][2]) if len(p[1])>2 else None
            d[name]=val
        for r in related:
            idx.setdefault(r,{}).update(d)
    return idx

SI_PREFIX_SCALE={'EXA':1e18,'PETA':1e15,'TERA':1e12,'GIGA':1e9,'MEGA':1e6,'KILO':1e3,'HECTO':1e2,'DECA':1e1,
                 'DECI':1e-1,'CENTI':1e-2,'MILLI':1e-3,'MICRO':1e-6,'NANO':1e-9,'PICO':1e-12,'FEMTO':1e-15,'ATTO':1e-18}

def _si_length_scale(m, eid):
    e=m.get(eid)
    if not e or e[0]!='IFCSIUNIT' or len(e[1])<4: return None
    a=e[1]; name=a[3].strip(".'"); prefix=a[2].strip(".'") if a[2] not in ('$',None) else None
    base=1000.0 if name=='METRE' else (1.0 if name=='MILLIMETRE' else None)
    if base is None: return None
    return base*SI_PREFIX_SCALE.get(prefix,1.0)

def length_unit_to_mm(m):
    """Scale factor from this file's declared length unit to millimetres. Native IFC
    geometric attributes (door OverallWidth/OverallHeight, coordinates, etc.) are
    stored in whatever unit IFCSIUNIT declares — usually metres, even for
    imperially-authored buildings — never assume they're already millimetres.
    Some exporters declare several IFCSIUNIT LENGTHUNIT entities (mm, m, dm all at
    once) with only ONE actually assigned as the project's unit — so resolve via
    IFCPROJECT -> IFCUNITASSIGNMENT rather than trusting whichever appears first."""
    projects=m.by('IFCPROJECT')
    if projects:
        _,_,pargs=projects[0]
        ua_ref=m.refs(pargs[8]) if len(pargs)>8 else []
        if ua_ref:
            ua=m.get(ua_ref[0])
            if ua and ua[0]=='IFCUNITASSIGNMENT':
                for uid in m.refs(ua[1][0]):
                    scale=_si_length_scale(m, uid)
                    if scale is not None: return scale
    for eid,typ,a in m.by('IFCSIUNIT'):
        scale=_si_length_scale(m, eid)
        if scale is not None: return scale
    return 1000.0  # no SI length unit declared: IFC's overwhelming real-world default is metres

def resolve_levels(m):
    """element id -> building-storey name, resolving the real containment patterns
    seen in exported files (not just the direct case):
      1. element --IFCRELCONTAINEDINSPATIALSTRUCTURE--> a storey directly.
      2. element --...--> a space, whose storey comes from IFCRELAGGREGATES
         (a storey aggregates the spaces on it — spaces are never related to a
         storey via IFCRELCONTAINEDINSPATIALSTRUCTURE at all).
      3. element is an aggregate child (e.g. a door built into a curtain wall,
         or a roof's own slabs) of something that resolves via #1/#2 — inherits
         its parent's storey.
    An element resolving to none of these is genuinely not assigned to any level
    (e.g. only linked to the building as a whole) — that's a real, not spurious,
    gap once handled this defensively."""
    storey_name={eid:sval(a[2]) for eid,typ,a in m.by('IFCBUILDINGSTOREY')}
    space_to_storey={}; agg_children={}
    for eid,typ,a in m.by('IFCRELAGGREGATES'):
        parents=m.refs(a[4]) if len(a)>4 else []
        if not parents: continue
        kids=m.refs(a[5]) if len(a)>5 else []
        for kid in kids: agg_children[kid]=parents[0]
        if parents[0] in storey_name:
            for kid in kids: space_to_storey[kid]=parents[0]
    elem_to_storey={}
    for eid,typ,a in m.by('IFCRELCONTAINEDINSPATIALSTRUCTURE'):
        related=m.refs(a[4]) if len(a)>4 else []
        structs=m.refs(a[5]) if len(a)>5 else []
        if not structs: continue
        sid=structs[0]
        resolved=sid if sid in storey_name else space_to_storey.get(sid)
        if resolved is not None:
            for rid in related: elem_to_storey[rid]=resolved
    for sid_space,sid_storey in space_to_storey.items():
        elem_to_storey.setdefault(sid_space,sid_storey)
    changed=True
    while changed:
        changed=False
        for kid,parent in agg_children.items():
            if kid not in elem_to_storey and parent in elem_to_storey:
                elem_to_storey[kid]=elem_to_storey[parent]; changed=True
    return {eid:storey_name.get(sid) for eid,sid in elem_to_storey.items()}

def elements(m, props):
    out=[]; seen_ids=set()
    mm=length_unit_to_mm(m)
    def add(eid, kind, name, extra):
        if eid in seen_ids: return  # guard: an entity should never be added under two kinds
        seen_ids.add(eid)
        d={'id':eid,'kind':kind,'name':name or kind}
        d.update(extra); d['props']=props.get(eid,{})
        out.append(d)
    def to_mm(v): return round(v*mm,1) if v is not None else None
    for eid,typ,a in m.by('IFCDOOR'):
        add(eid,'door',sval(a[2]),{'width_mm':to_mm(sval(a[9])) if len(a)>9 else None,
                                   'height_mm':to_mm(sval(a[8])) if len(a)>8 else None})
    for eid,typ,a in m.by('IFCSPACE'):
        add(eid,'space',sval(a[2]),{})
    for eid,typ,a in m.by('IFCWALL'):
        add(eid,'wall',sval(a[2]),{})
    for eid,typ,a in m.by('IFCWALLSTANDARDCASE'):
        add(eid,'wall',sval(a[2]),{})
    for eid,typ,a in m.by('IFCWINDOW'):
        add(eid,'window',sval(a[2]),{})
    for eid,typ,a in m.by('IFCCURTAINWALL'):
        add(eid,'curtainwall',sval(a[2]),{})
    for eid,typ,a in m.by('IFCPLATE'):
        add(eid,'plate',sval(a[2]),{})
    for eid,typ,a in m.by('IFCSANITARYTERMINAL'):
        add(eid,'sanitary',sval(a[2]),{})
    for eid,typ,a in m.by('IFCBEAM'):
        add(eid,'beam',sval(a[2]),{})
    for eid,typ,a in m.by('IFCCOLUMN'):
        add(eid,'column',sval(a[2]),{})
    for eid,typ,a in m.by('IFCFLOWSEGMENT'):
        add(eid,'flowsegment',sval(a[2]),{})
    for eid,typ,a in m.by('IFCSLAB'):
        add(eid,'slab',sval(a[2]),{})
    for eid,typ,a in m.by('IFCROOF'):
        add(eid,'roof',sval(a[2]),{})
    for eid,typ,a in m.by('IFCSTAIR'):
        add(eid,'stair',sval(a[2]),{})
    for eid,typ,a in m.by('IFCSTAIRFLIGHT'):
        add(eid,'stairflight',sval(a[2]),{})
    for eid,typ,a in m.by('IFCRAILING'):
        add(eid,'railing',sval(a[2]),{})
    for eid,typ,a in m.by('IFCFOOTING'):
        add(eid,'footing',sval(a[2]),{})
    for eid,typ,a in m.by('IFCMEMBER'):
        add(eid,'member',sval(a[2]),{})
    for eid,typ,a in m.by('IFCCOVERING'):
        add(eid,'covering',sval(a[2]),{})
    for eid,typ,a in m.by('IFCFURNISHINGELEMENT'):
        add(eid,'furnishing',sval(a[2]),{})
    levels=resolve_levels(m)
    for d in out: d['level']=levels.get(d['id'])
    return out

def parse_mesh_entity(m, eid):
    """Parse one specific IFCTRIANGULATEDFACESET entity into {'type':'mesh','verts':...,'tris':...}."""
    e=m.get(eid)
    if not e or e[0]!='IFCTRIANGULATEDFACESET': return None
    a=e[1]
    plist_id=m.refs(a[0])
    if not plist_id: return None
    pl=m.get(plist_id[0])
    if not pl: return None
    pts=[tuple(map(float,g.split(','))) for g in re.findall(r'\(([^()]+)\)',pl[1][0])]
    tri_src=a[-2] if len(a)>=2 else ''
    tris=[tuple(int(x) for x in t.split(',')) for t in re.findall(r'\(([^()]+)\)',tri_src)]
    tris=[(x-1,y-1,z-1) for (x,y,z) in tris if max(x,y,z)<=len(pts) and min(x,y,z)>=1]
    if not tris: return None
    return {'type':'mesh','verts':pts,'tris':tris,'welded':True}

def _polyline_points(m, eid):
    e=m.get(eid)
    if not e or e[0]!='IFCPOLYLINE': return None
    pts=[]
    for cp in m.refs(e[1][0]):
        c=m.get(cp)
        if c and c[0]=='IFCCARTESIANPOINT':
            pts.append(tuple(map(float,re.findall(r'-?\d+\.?\d*',c[1][0]))))
    return pts or None

def _profile_polygon(m, prof_id):
    """A 2D polygon (list of (x,y)) for a profile-definition entity, centered on its
    own local origin. Real IFC exporters mostly use parametric profiles (rectangle,
    circle, I-shape) defined by dimensions, not explicit point lists — handling only
    polyline-bounded profiles (the original approach) misses most real beams/columns."""
    prof=m.get(prof_id)
    if not prof: return None
    typ,a=prof
    if typ=='IFCRECTANGLEPROFILEDEF' and len(a)>4:
        xd=sval(a[3]); yd=sval(a[4])
        if not xd or not yd: return None
        hx,hy=xd/2,yd/2
        return [(-hx,-hy),(hx,-hy),(hx,hy),(-hx,hy)]
    if typ in ('IFCCIRCLEPROFILEDEF','IFCCIRCLEHOLLOWPROFILEDEF') and len(a)>3:
        # hollow tube (e.g. structural HSS/truss members) shares Radius at the same
        # index as a solid circle; the wall-thickness distinction doesn't matter for
        # a small illustrative sketch, so draw the outer boundary either way.
        r=sval(a[3])
        if not r: return None
        n=16
        return [(r*math.cos(2*math.pi*i/n), r*math.sin(2*math.pi*i/n)) for i in range(n)]
    if typ=='IFCISHAPEPROFILEDEF' and len(a)>6:
        # OverallWidth, OverallDepth, WebThickness, FlangeThickness (verified against
        # real steel-section dimensions, e.g. W310X60 -> 0.203/0.303/0.0075/0.0131)
        bw=sval(a[3]); d=sval(a[4]); tw=sval(a[5]); tf=sval(a[6])
        if not (bw and d and tw and tf): return None
        hb,hd,htw=bw/2,d/2,tw/2
        return [(-hb,-hd),(hb,-hd),(hb,-hd+tf),(htw,-hd+tf),
                (htw,hd-tf),(hb,hd-tf),(hb,hd),(-hb,hd),
                (-hb,hd-tf),(-htw,hd-tf),(-htw,-hd+tf),(-hb,-hd+tf)]
    if typ in ('IFCARBITRARYCLOSEDPROFILEDEF','IFCARBITRARYPROFILEDEFWITHVOIDS') and len(a)>2:
        outer=m.refs(a[2])
        if outer: return _polyline_points(m, outer[0])
        return None
    return None

def parse_extrusion_entity(m, eid):
    """Parse one specific IFCEXTRUDEDAREASOLID entity into {'type':'extrusion','profile':...,'depth':...}."""
    e=m.get(eid)
    if not e or e[0]!='IFCEXTRUDEDAREASOLID': return None
    a=e[1]
    depth=sval(a[3]) if len(a)>3 else None
    prof_id=m.refs(a[0])
    poly=_profile_polygon(m, prof_id[0]) if prof_id else None
    if poly and depth:
        return {'type':'extrusion','profile':poly,'depth':depth}
    return None

def parse_facetedbrep_entity(m, eid):
    """Parse one IFCFACETEDBREP (closed shell of polygon faces — common for doors,
    furniture, and other non-extruded shapes) into the same {'type':'mesh',...} shape
    parse_mesh_entity produces, so both feed the same renderer. Each face's outer
    boundary loop is fan-triangulated; fine for small/near-planar faces in a thumbnail."""
    e=m.get(eid)
    if not e or e[0]!='IFCFACETEDBREP': return None
    shell_ref=m.refs(e[1][0])
    if not shell_ref: return None
    shell=m.get(shell_ref[0])
    if not shell or shell[0]!='IFCCLOSEDSHELL': return None
    verts=[]; tris=[]
    for fid in m.refs(shell[1][0]):
        face=m.get(fid)
        if not face or face[0]!='IFCFACE': continue
        for bid in m.refs(face[1][0]):
            bound=m.get(bid)
            if not bound or bound[0] not in ('IFCFACEOUTERBOUND','IFCFACEBOUND'): continue
            loop_ref=m.refs(bound[1][0])
            if not loop_ref: continue
            loop=m.get(loop_ref[0])
            if not loop or loop[0]!='IFCPOLYLOOP': continue
            pts=[]
            for pid in m.refs(loop[1][0]):
                pe=m.get(pid)
                if pe and pe[0]=='IFCCARTESIANPOINT':
                    pts.append(tuple(map(float,re.findall(r'-?\d+\.?\d*',pe[1][0]))))
            if len(pts)<3: continue
            base=len(verts); verts.extend(pts)
            for i in range(1,len(pts)-1):
                tris.append((base,base+i,base+i+1))
    if not tris: return None
    # each face's vertices are independent (not welded to neighbouring faces), so this
    # is only valid for rendering/diagrams — never for a watertight/manifold edge check
    return {'type':'mesh','verts':verts,'tris':tris,'welded':False}

def geometry(m):
    """Extract all renderable geometry in the file: triangulated meshes + extruded boxes."""
    meshes=[parse_mesh_entity(m,eid) for eid,typ,a in m.by('IFCTRIANGULATEDFACESET')]
    meshes+=[parse_facetedbrep_entity(m,eid) for eid,typ,a in m.by('IFCFACETEDBREP')]
    meshes=[g for g in meshes if g]
    extrusions=[parse_extrusion_entity(m,eid) for eid,typ,a in m.by('IFCEXTRUDEDAREASOLID')]
    extrusions=[g for g in extrusions if g]
    return meshes, extrusions

GEOM_TYPES={'IFCEXTRUDEDAREASOLID','IFCTRIANGULATEDFACESET','IFCFACETEDBREP'}

def find_geometry_ids_for_element(m, eid, max_depth=8):
    """Walk references outward from this element's Representation attribute (IfcProduct
    attribute index 6, consistent across IFCWALL/IFCBEAM/IFCSLAB/etc.) to find the
    geometry entities that actually define ITS shape, regardless of how many wrapper
    entities (IFCPRODUCTDEFINITIONSHAPE, IFCSHAPEREPRESENTATION, ...) sit in between."""
    ent=m.get(eid)
    if not ent or len(ent[1])<7: return []
    frontier=m.refs(ent[1][6])
    seen=set(); found=[]
    depth=0
    while frontier and depth<max_depth:
        nxt=[]
        for rid in frontier:
            if rid in seen: continue
            seen.add(rid)
            e=m.get(rid)
            if not e: continue
            typ,args=e
            if typ in GEOM_TYPES:
                found.append(rid); continue
            nxt.extend(m.refs(' '.join(args)))
        frontier=nxt; depth+=1
    return found

def element_geometry(m, els):
    """id(str) -> one parsed geometry dict, for elements whose own shape we could resolve.
    One representative piece of geometry per element is enough for a small diagram."""
    out={}
    for el in els:
        for gid in find_geometry_ids_for_element(m, el['id']):
            g=parse_mesh_entity(m,gid) or parse_extrusion_entity(m,gid) or parse_facetedbrep_entity(m,gid)
            if g:
                out[str(el['id'])]=g
                break
    return out

def main():
    path=sys.argv[1] if len(sys.argv)>1 else 'wall-with-opening-and-window.ifc'
    m=parse(path)
    props=build_prop_index(m)
    els=elements(m,props)
    meshes,extr=geometry(m)
    elg=element_geometry(m,els)
    schema=re.search(r"FILE_SCHEMA\s*\(\(\s*'([^']+)'",m.txt)
    facts={
        'source_file':path,
        'schema':schema.group(1) if schema else '?',
        'provenance':header_info(m.txt),
        'element_counts':{k:sum(1 for e in els if e['kind']==k) for k in set(e['kind'] for e in els)},
        'elements':els,
        'geometry_summary':{'meshes':len(meshes),'extrusions':len(extr)},
    }
    json.dump(facts,open('facts.json','w',encoding='utf-8'),indent=2)
    json.dump({'meshes':meshes,'extrusions':extr,'element_geom':elg},open('model.json','w',encoding='utf-8'))
    if os.path.exists('ai_findings.json'):
        os.remove('ai_findings.json')  # stale AI findings belong to whatever file was extracted before this one
    print("Wrote facts.json and model.json")
    print("Elements:",facts['element_counts'] or "(none — geometry-only file)")
    print("Geometry:",facts['geometry_summary'])

if __name__=='__main__':
    main()
