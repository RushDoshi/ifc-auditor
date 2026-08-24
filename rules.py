"""
rules.py — element-type-aware audit rules. Deterministic, no AI.
Reads facts.json + model.json, writes audit.json (findings + verdict).
Usage: python3 rules.py
"""
import sys, json, re
from collections import Counter

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, 'reconfigure'): _stream.reconfigure(encoding='utf-8', errors='replace')


def load_ai_findings():
    import os,json
    if os.path.exists('ai_findings.json'):
        try: return json.load(open('ai_findings.json',encoding='utf-8'))
        except: return []
    return []

JARGON_PATTERNS = [
    (r'\bIFC[A-Z]{3,}\b', 'raw IFC entity type name (e.g. IFCROOF) — describe it in plain English instead'),
    (r'\b[A-Z][a-z]+(?:[A-Z][a-z]+){1,}\b', 'raw camelCase property name (e.g. FireRating, LoadBearing) — use the plain-English term'),
    (r'\b\w+\s*:\s*(?:true|false|True|False)\b', 'raw boolean property syntax (e.g. "LoadBearing: true") — say "marked as load-bearing" instead'),
]

def check_jargon(findings, label):
    """Every finding here started as free-text prose written by whoever reasoned about
    the file — nothing stops raw IFC jargon (FireRating, IFCROOF, LoadBearing: true)
    from leaking into it the way plain code never would. This is the generic guard:
    scan every run, on every file, and print a nudge instead of relying on someone
    remembering to proofread. Warnings only — never blocks the build."""
    hits=[]
    for f in findings:
        for field in ('title','detail'):
            text=f.get(field,'')
            for pat,why in JARGON_PATTERNS:
                for m in re.finditer(pat,text):
                    hits.append((f.get('title','?')[:50], field, m.group(0), why))
    if hits:
        print(f"\n⚠ jargon check ({label}): {len(hits)} possible raw-property leak(s) — "
              f"consider rewording in plain English:")
        for title,field,match,why in hits[:15]:
            print(f"   [{field}] \"{match}\" in \"{title}...\" — {why}")

def F(level,title,detail,element_ids=None):
    f={'level':level,'title':title,'detail':detail}
    if element_ids: f['element_ids']=element_ids
    return f

def getprop(pr, key):
    """Read a property, but treat one specific exporter defect as if the property
    were never set: some tools leave an unfilled template field's value as the
    property's own name instead of a real value or null (e.g. FireRating carries
    the literal text 'FireRating'). A plain `if not pr.get('FireRating')` check
    would read that as 'present' since a non-empty string is truthy — silently
    turning a real missing-data finding into a false negative. Confirmed present
    in real exported files, not a hypothetical."""
    v = pr.get(key)
    if isinstance(v, str) and v.strip().lower() == key.strip().lower():
        return None
    return v

def _num(v):
    """Coerce a value expected to be numeric before it's used in a comparison.
    Real-world IFC files sometimes store garbage in a numeric property (e.g. a
    label value copied into a numeric field by a bad export) — treat anything
    that can't be read as a number as absent data rather than crashing the
    whole audit on one bad property in one element."""
    if isinstance(v, bool): return None
    if isinstance(v, (int, float)): return v
    if isinstance(v, str):
        try: return float(v)
        except ValueError: return None
    return None

def audit_door(d):
    out=[]; w=_num(d.get('width_mm')); pr=d['props']
    fr=getprop(pr,'FireRating')
    # Pset_DoorCommon calls this 'FireExit', but some exporters (seen in real files)
    # write 'IsFireExit' instead — check both rather than silently reading as absent.
    exit_=bool(getprop(pr,'FireExit') or getprop(pr,'IsFireExit') or getprop(pr,'IsExternal'))
    ids=[d['id']]
    if w is not None:
        if exit_ and w<850: out.append(F('fail',f"{d['name']} — {w:.0f} mm wide (min 850 mm)",
            "Escape/exit door below the 850 mm clear-width minimum. Fails Approved Doc B.",ids))
        elif w<850: out.append(F('warn',f"{d['name']} — {w:.0f} mm (internal, low traffic)",
            "Below 850 mm but not a final exit — acceptable as a warning.",ids))
    if not fr: out.append(F('fail',f"{d['name']} — no fire rating recorded",
        "Door on an escape route has no FireRating (FD30/FD60). Cannot be certified.",ids))
    return out

def audit_space(s):
    out=[]; pr=s['props']; ids=[s['id']]
    occ=_num(pr.get('OccupancyNumber')); td=_num(pr.get('TravelDistance')); ex=_num(pr.get('NumberOfExits'))
    if td is not None and ex is not None and ex<=1 and td>18000:
        out.append(F('fail',f"{s['name']} — escape distance {td/1000:.0f} m (limit 18 m)",
            "Single-direction travel distance exceeds 18 m. Occupants can be cut off by smoke.",ids))
    if occ is not None and ex is not None and occ>60 and ex<2:
        out.append(F('fail',f"{s['name']} — {occ} people, only {ex} exit",
            "High-occupancy space needs ≥2 independent exits. Single exit becomes a crush point.",ids))
    if occ is None or td is None or ex is None:
        out.append(F('warn',f"{s['name']} — incomplete fire-safety data",
            "Missing occupancy / travel distance / exit count — cannot fully certify.",ids))
    return out

def audit_wall(w):
    out=[]; pr=w['props']; ids=[w['id']]
    if not getprop(pr,'FireRating'):
        out.append(F('fail',f"{w['name'] or 'Wall'} — no fire rating recorded",
            "External/partition wall carries no fire rating. Compartmentation cannot be certified.",ids))
    if pr.get('IsExternal') and not getprop(pr,'ThermalTransmittance'):
        out.append(F('warn',f"{w['name'] or 'Wall'} — no thermal performance (U-value) recorded",
            "External wall has no thermal transmittance (U-value) on record — energy performance unknown.",ids))
    return out

def audit_window(win, walls):
    out=[]; pr=win['props']; ids=[win['id']]
    u=_num(pr.get('ThermalTransmittance')); glz=_num(pr.get('GlazingAreaFraction'))
    wall_us=[v for w in walls if (v:=_num(w['props'].get('ThermalTransmittance'))) is not None]
    if u is not None and wall_us and u in wall_us:
        out.append(F('fail',f"{win['name'] or 'Window'} — U-value {u} equals the wall's",
            "A glazed window can't insulate as well as a solid wall (real ≈1.2–1.6). Value looks copied — ruins energy calcs.",ids))
    if glz is not None and glz>=0.6:
        out.append(F('warn',f"{win['name'] or 'Window'} — {glz*100:.0f}% glazing",
            "High glazing fraction; combined with a suspect U-value this badly under-models heat loss.",ids))
    if not getprop(pr,'FireRating'):
        out.append(F('warn',f"{win['name'] or 'Window'} — no fire rating recorded",
            "Window fire rating is blank — flag if it sits on a fire-rated wall.",ids))
    return out

def audit_level(e):
    """Applies to every element kind, not just the ruled ones: an element with no
    resolvable building-storey association won't show up on the right floor plan,
    and any schedule or quantity takeoff filtered by level will silently miss it."""
    if e.get('level') is not None: return []
    return [F('warn', f"{e['name'] or e['kind'].capitalize()} — no level/storey association",
        "This element isn't linked to any building storey in the model. It won't appear on "
        "the correct floor plan, and any schedule or quantity takeoff filtered by level will "
        "silently miss it.", [e['id']])]

ROOM_CLASSIFICATION_FIELDS = ['Department', 'Space Type', 'Room Type', 'Occupancy Type']

def audit_room_classification(spaces):
    """Room/department classification is a field some modelling teams populate
    heavily and others never touch at all — verified across real files: one file
    had it on 229 of 651 rooms, three others had it on zero. Flagging its absence
    unconditionally would be 100% noise on any file that simply doesn't use the
    field. Only flag a room for missing it when other rooms in this SAME file
    demonstrably do have a real classification — that's a real inconsistency,
    not an unused Revit parameter."""
    have_any = any(any(getprop(s['props'], k) for k in ROOM_CLASSIFICATION_FIELDS) for s in spaces)
    if not have_any: return []
    out = []
    for s in spaces:
        if not any(getprop(s['props'], k) for k in ROOM_CLASSIFICATION_FIELDS):
            out.append(F('warn', f"{s['name']} — no department/room classification recorded",
                "Other rooms in this model record a space type or department, but this one "
                "doesn't — it will be silently skipped by any schedule, area report, or cost "
                "allocation grouped by department.", [s['id']]))
    return out

# Verified against real files, not guessed: these exact property names appear as
# genuine COBie/FM property sets in real exports (Duplex_IFC.ifc, Architecture
# Design 5.ifc), attached to doors, walls, windows, beams, slabs, roofs, stairs,
# railings, footings, coverings and furnishings — the kinds actually observed
# carrying them. Spaces, stairflights and members were checked too and do NOT
# carry their own copy (their parent element does), so they're excluded rather
# than guessed at.
DIGITAL_TWIN_FIELDS = ['Manufacturer','SerialNumber','BarCode','AssetIdentifier','TagNumber',
                       'InstallationDate','WarrantyStartDate','WarrantyDurationLabor',
                       'WarrantyDurationParts','ModelReference','ModelLabel']
DIGITAL_TWIN_KINDS = {'door','window','wall','beam','slab','roof','stair','railing',
                      'footing','covering','furnishing'}

# No file checked has ever carried any of these — verified by grepping the raw IFC
# text, not just the parsed properties, across every sample file. Scoped to the
# structural/material-quantity kinds embodied-carbon reporting actually cares about.
CARBON_FIELDS = ['GlobalWarmingPotential','EmbodiedCarbon','CarbonFootprint',
                 'EnvironmentalProductDeclaration','EPD']
CARBON_KINDS = {'column','beam','slab','wall','roof','footing'}

def _readiness(candidates, fields):
    """What fraction of these elements carry at least one real (non-placeholder,
    via getprop) value in `fields`. Returns None if there's nothing of this kind
    in the model at all, rather than a misleading 0%."""
    if not candidates: return None
    ready_ids=set()
    for e in candidates:
        if any(getprop(e['props'], f) for f in fields):
            ready_ids.add(e['id'])
    missing=[e for e in candidates if e['id'] not in ready_ids]
    total=len(candidates)
    return {'score_pct': round(100*len(ready_ids)/total, 1),
            'ready_count': len(ready_ids), 'total_count': total,
            'missing_ids': [e['id'] for e in missing],
            'missing_names': [e['name'] for e in missing[:6]]}

def digital_twin_readiness(els):
    return _readiness([e for e in els if e['kind'] in DIGITAL_TWIN_KINDS], DIGITAL_TWIN_FIELDS)

def embodied_carbon_readiness(els):
    return _readiness([e for e in els if e['kind'] in CARBON_KINDS], CARBON_FIELDS)

def audit_mesh(model):
    out=[]
    for mesh in model.get('meshes',[]):
        if not mesh.get('welded', True): continue  # unwelded (e.g. per-face B-rep) meshes
        verts=mesh['verts']; tris=mesh['tris']       # can't be checked for watertightness
        ec=Counter()
        for t in tris:
            for e in [(t[0],t[1]),(t[1],t[2]),(t[2],t[0])]:
                ec[tuple(sorted(e))]+=1
        openb=sum(1 for v in ec.values() if v==1)
        nonman=sum(1 for v in ec.values() if v>2)
        if openb>0:
            out.append(F('warn',f"Mesh not watertight — {openb} open edges",
                "Surface shell, not a sealed solid. Volume can't be computed; needs repair before print/simulation."))
        if nonman>0:
            out.append(F('fail',f"Mesh non-manifold — {nonman} bad edges",
                "Edges shared by >2 faces. Will break downstream geometry engines."))
        if not openb and not nonman:
            out.append(F('ok',"Mesh is watertight & manifold","Clean solid geometry."))
    return out


RULED_KINDS = {'door','space','wall','window'}

def ai_handoff(facts):
    """Write ai_prompt.txt: the raw facts of elements the rule engine cannot judge,
    so Claude Code can reason about them from first principles (no rule exists)."""
    unruled=[e for e in facts['elements'] if e['kind'] not in RULED_KINDS]
    lines=[]
    lines.append("You are an expert building-model auditor.")
    lines.append("The deterministic rule engine has NO rules for the elements below.")
    lines.append("Reason from first principles: for each element, what critical")
    lines.append("properties SHOULD exist, what is missing, and what is the real-world")
    lines.append("consequence? Label every finding 'AI-reasoned (no rule existed)'.\n")
    for e in unruled:
        lines.append(f"ELEMENT: {e['kind'].upper()}  name='{e['name']}'")
        lines.append(f"  properties present: {e.get('props',{})}")
        extra={k:v for k,v in e.items() if k not in ('id','kind','name','props')}
        if extra: lines.append(f"  other: {extra}")
        lines.append("")
    open('ai_prompt.txt','w',encoding='utf-8').write("\n".join(lines))
    return unruled

def dedupe_findings(items):
    """Guard against the same (level, title, detail) finding appearing twice — a rule
    firing more than once for the same element, or a copy-paste slip when authoring
    ai_findings.json — so the KPI counts and the rendered cards can never silently
    disagree. Keeps first-seen order; merges element_ids if a duplicate carries any."""
    seen={}; out=[]
    for f in items:
        key=(f['level'], f['title'], f['detail'])
        if key in seen:
            existing=seen[key]
            if 'element_ids' in f or 'element_ids' in existing:
                existing['element_ids']=list(dict.fromkeys(
                    (existing.get('element_ids') or [])+(f.get('element_ids') or [])))
            continue
        seen[key]=f; out.append(f)
    return out

def main():
    facts=json.load(open('facts.json',encoding='utf-8'))
    model=json.load(open('model.json',encoding='utf-8'))
    els=facts['elements']
    walls=[e for e in els if e['kind']=='wall']
    findings=[]
    for e in els:
        if e['kind']=='door': findings+=audit_door(e)
        elif e['kind']=='space': findings+=audit_space(e)
        elif e['kind']=='wall': findings+=audit_wall(e)
        elif e['kind']=='window': findings+=audit_window(e,walls)
        findings+=audit_level(e)
    findings+=audit_mesh(model)
    findings+=audit_room_classification([e for e in els if e['kind']=='space'])
    findings=dedupe_findings(findings)
    # Split: rule-engine findings above are deterministic. Now the AI lane.
    unruled = ai_handoff(facts)
    ai_findings = dedupe_findings(load_ai_findings())  # pre-generated or Claude-Code-written
    check_jargon(ai_findings, 'ai_findings.json')
    if not findings and not ai_findings:
        findings=[F('warn','No auditable properties found',
            "File has geometry but no fire/thermal/quantity data to check.")]
    # If AI covered unruled elements, don't show the empty-rule noise finding
    if ai_findings:
        findings=[f for f in findings if f['title']!='No auditable properties found']
    allf=findings+ai_findings
    nf=sum(1 for f in allf if f['level']=='fail')
    nw=sum(1 for f in allf if f['level']=='warn')
    if nf: verdict=f"❌ NOT COMPLIANT — {nf} critical failure(s), {nw} warning(s)"
    elif nw: verdict=f"⚠ REVIEW NEEDED — {nw} warning(s), no hard failures"
    else: verdict="✅ PASSED — no issues found"
    # order worst-first
    order={'fail':0,'warn':1,'ok':2}
    findings.sort(key=lambda f:order[f['level']])
    audit={'source':f"{facts['source_file']} · {facts['schema']}",
           'provenance':facts.get('provenance',{}),
           'verdict':verdict,
           'rule_findings':findings,
           'ai_findings':ai_findings,
           'unruled_elements':[{'kind':e['kind'],'name':e['name']} for e in unruled],
           'element_counts':facts['element_counts'],
           'digital_twin_readiness':digital_twin_readiness(els),
           'embodied_carbon_readiness':embodied_carbon_readiness(els)}
    json.dump(audit,open('audit.json','w',encoding='utf-8'),indent=2,ensure_ascii=False)
    print(verdict)
    for f in findings: print(f"  [{f['level'].upper():4s}] {f['title']}")

if __name__=='__main__':
    main()
