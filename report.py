"""
report.py — generates a presentation-ready PDF audit report from audit.json.
Usage: python3 report.py   (reads audit.json, writes audit-report.pdf)
"""
import sys, re, json, datetime
from collections import defaultdict

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, 'reconfigure'): _stream.reconfigure(encoding='utf-8', errors='replace')

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Flowable, KeepTogether
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase.pdfmetrics import stringWidth

PAGE_W, PAGE_H = A4
MARGIN = 15*mm
CW = PAGE_W - 2*MARGIN
GAP = 5*mm
PAD = 9
ACCENT = 3.2

C = {
 'ink':    colors.HexColor('#161f2e'),
 'dim':    colors.HexColor('#5b6b7d'),
 'fail':   colors.HexColor('#d1443a'),
 'warn':   colors.HexColor('#dc8b1f'),
 'ok':     colors.HexColor('#1e8449'),
 'ai':     colors.HexColor('#2f6fdb'),
 'line':   colors.HexColor('#dde3ea'),
 'bg':     colors.HexColor('#f4f6f9'),
 'fail_t': colors.HexColor('#fbeae8'),
 'warn_t': colors.HexColor('#fdf1e0'),
 'ok_t':   colors.HexColor('#e8f6ee'),
 'ai_t':   colors.HexColor('#eaf1fd'),
 'slate':  colors.HexColor('#3d4a5a'),
 'white':  colors.white,
}
LEVEL_COLOR = {'fail':C['fail'],'warn':C['warn'],'ok':C['ok'],'info':C['ai']}
LEVEL_TINT  = {'fail':C['fail_t'],'warn':C['warn_t'],'ok':C['ok_t'],'info':C['ai_t']}
LEVEL_BADGE = {'fail':'CRITICAL','warn':'WARNING','ok':'PASS','info':'NOTE'}
HEX = {'fail':'#d1443a','warn':'#dc8b1f','ok':'#1e8449','ai':'#2f6fdb','ink':'#161f2e'}

SS = getSampleStyleSheet()
def style(name, **kw):
    b = ParagraphStyle(name, parent=SS['Normal'])
    for k, v in kw.items(): setattr(b, k, v)
    return b

ST = {
 'mast_title': style('mtt', fontName='Helvetica-Bold', fontSize=18, textColor=colors.white, leading=21),
 'mast_sub':   style('mts', fontName='Helvetica', fontSize=8.8, textColor=colors.HexColor('#c7d0dc'), leading=12),
 'mast_tag':   style('mtg', fontName='Helvetica-Bold', fontSize=6.8, textColor=colors.HexColor('#9fb0c4'), leading=9),
 'hero_head':  style('hh', fontName='Helvetica-Bold', fontSize=21, textColor=colors.white, leading=23),
 'hero_sub':   style('hs', fontName='Helvetica', fontSize=9.6, textColor=colors.white, leading=13),
 'kpi_num':    style('kn', fontName='Helvetica-Bold', fontSize=25, leading=27),
 'kpi_label':  style('kl', fontName='Helvetica-Bold', fontSize=7.4, textColor=C['dim'], leading=10),
 'lane_head':  style('lh', fontName='Helvetica-Bold', fontSize=10.5, textColor=colors.white, leading=13),
 'lane_count': style('lco', fontName='Helvetica', fontSize=8.3, textColor=colors.white, leading=11),
 'card_title': style('ct', fontName='Helvetica-Bold', fontSize=9.8, textColor=C['ink'], leading=12.5),
 'card_body':  style('cb', fontName='Helvetica', fontSize=8.7, textColor=C['dim'], leading=12),
 'cmp_label':  style('cml', fontName='Helvetica-Bold', fontSize=8.6, textColor=colors.white, leading=11),
 'cmp_num':    style('cmn', fontName='Helvetica-Bold', fontSize=28, textColor=colors.white, leading=30),
 'cmp_sub':    style('cms', fontName='Helvetica', fontSize=7.8, textColor=colors.white, leading=10.5),
 'callout':    style('co', fontName='Helvetica', fontSize=8.6, textColor=C['ink'], leading=12),
 'foot':       style('fo', fontName='Helvetica', fontSize=7.2, textColor=C['dim'], leading=9.3),
 'empty':      style('em', fontName='Helvetica-Oblique', fontSize=9, textColor=C['dim'], leading=12),
 'chip_label': style('chl', fontName='Helvetica-Bold', fontSize=6.8, textColor=C['dim'], leading=9),
 'mast_why':   style('mtw', fontName='Helvetica-Oblique', fontSize=7.4, textColor=colors.HexColor('#9fb0c4'), leading=10),
 'note_title': style('ntt', fontName='Helvetica-Bold', fontSize=8.2, textColor=C['slate'], leading=10.5),
 'note_body':  style('ntb', fontName='Helvetica', fontSize=8.0, textColor=C['dim'], leading=11.2),
}

# ---------------------------------------------------------------- vector icons (no emoji/glyph deps)

def _icon_check(c, cx, cy, r, color):
    c.setStrokeColor(color); c.setLineWidth(max(1.6, r*0.22)); c.setLineCap(1); c.setLineJoin(1)
    p = c.beginPath()
    p.moveTo(cx-r*0.5, cy-r*0.03); p.lineTo(cx-r*0.12, cy-r*0.42); p.lineTo(cx+r*0.55, cy+r*0.38)
    c.drawPath(p, stroke=1, fill=0)

def _icon_cross(c, cx, cy, r, color):
    c.setStrokeColor(color); c.setLineWidth(max(1.6, r*0.22)); c.setLineCap(1)
    c.line(cx-r*0.42, cy-r*0.42, cx+r*0.42, cy+r*0.42)
    c.line(cx-r*0.42, cy+r*0.42, cx+r*0.42, cy-r*0.42)

def _icon_bang(c, cx, cy, r, color):
    c.setStrokeColor(color); c.setLineWidth(max(1.8, r*0.26)); c.setLineCap(1)
    c.line(cx, cy+r*0.5, cx, cy-r*0.05)
    c.setFillColor(color); c.circle(cx, cy-r*0.42, max(0.9, r*0.09), stroke=0, fill=1)

ICON_FN = {'fail':_icon_cross, 'warn':_icon_bang, 'ok':_icon_check}

def _iso_project(pt):
    """Simple isometric-style projection: profile in XY, extruded along Z
    (matches the convention viewer.html already uses for the live 3D viewer)."""
    x=pt[0]; y=pt[1] if len(pt)>1 else 0; z=pt[2] if len(pt)>2 else 0
    sx=(x-z)*0.8660254
    sy=(x+z)*0.5-y
    return sx, sy

def _fit_points(pts2d, w, h, pad=5):
    xs=[p[0] for p in pts2d]; ys=[p[1] for p in pts2d]
    spanx=(max(xs)-min(xs)) or 1; spany=(max(ys)-min(ys)) or 1
    scale=min((w-2*pad)/spanx, (h-2*pad)/spany)
    cx=(min(xs)+max(xs))/2; cy=(min(ys)+max(ys))/2
    return [((p[0]-cx)*scale+w/2, (p[1]-cy)*scale+h/2) for p in pts2d]

def _poly(c, pts, fill=None, stroke=None, width=0.7):
    if len(pts)<2: return
    if fill is not None: c.setFillColor(fill)
    if stroke is not None: c.setStrokeColor(stroke); c.setLineWidth(width)
    p=c.beginPath(); p.moveTo(*pts[0])
    for pt in pts[1:]: p.lineTo(*pt)
    p.close()
    c.drawPath(p, fill=1 if fill is not None else 0, stroke=1 if stroke is not None else 0)

class ElementDiagram(Flowable):
    """A small isometric sketch of the ACTUAL element the finding refers to — its real
    extrusion profile or mesh triangles, pulled from model.json. Never a stock icon.
    Falls back to an honest 'no geometry' placeholder rather than faking a shape."""
    def __init__(self, geom, size, accent, tint):
        super().__init__(); self.geom=geom; self.size=size; self.accent=accent; self.tint=tint
    def wrap(self, aw, ah): return self.size, self.size
    def draw(self):
        c=self.canv; s=self.size
        c.setFillColor(colors.white); c.setStrokeColor(C['line']); c.setLineWidth(0.7)
        c.roundRect(0,0,s,s,4, fill=1, stroke=1)
        g=self.geom
        if not g:
            c.setDash(2,2); c.setStrokeColor(C['line'])
            c.roundRect(4,4,s-8,s-8,3, fill=0, stroke=1); c.setDash()
            c.setFillColor(C['dim']); c.setFont('Helvetica',6)
            c.drawCentredString(s/2, s/2-2.5, "no geometry")
            return
        if g['type']=='extrusion':
            profile=g['profile']; depth=g['depth']
            front=[_iso_project((p[0], p[1] if len(p)>1 else 0, 0)) for p in profile]
            back=[_iso_project((p[0], p[1] if len(p)>1 else 0, depth)) for p in profile]
            fitted=_fit_points(front+back, s, s)
            n=len(front); ff=fitted[:n]; bf=fitted[n:]
            _poly(c, bf, fill=colors.white, stroke=C['line'], width=0.6)
            c.setStrokeColor(C['line']); c.setLineWidth(0.6)
            for a,b in zip(ff,bf): c.line(a[0],a[1],b[0],b[1])
            _poly(c, ff, fill=self.tint, stroke=self.accent, width=1.1)
        elif g['type']=='mesh':
            verts=g['verts']; tris=g['tris']
            proj=[_iso_project(v) for v in verts]
            fitted=_fit_points(proj, s, s)
            def depth_key(t): return sum(verts[i][0]+verts[i][2] for i in t if i<len(verts))
            for t in sorted(tris, key=depth_key):
                pts=[fitted[i] for i in t if i<len(fitted)]
                if len(pts)==3: _poly(c, pts, fill=self.tint, stroke=self.accent, width=0.5)

class ChipList(Flowable):
    """A wrapped row of small pill tags for 'which elements does this cover' — instead
    of a run-on 'Affected: a; b; c...' sentence. Truncates with a '+N more' tag so one
    finding covering 57 walls doesn't become a wall of text."""
    def __init__(self, items, width, max_shown=6, fsize=7.4):
        super().__init__()
        self.width=width; self.fsize=fsize
        shown=items[:max_shown]
        self.chips=[(self._shorten(s), False) for s in shown]
        extra=len(items)-len(shown)
        if extra>0: self.chips.append((f"+{extra} more", True))
        self._rows=None; self._h=None

    @staticmethod
    def _shorten(s, limit=40):
        return s if len(s)<=limit else s[:limit-1]+'…'

    def _chip_w(self, text):
        return stringWidth(text,'Helvetica',self.fsize)+14

    def wrap(self, aw, ah):
        x=0; row=[]; rows=[row]
        for text,is_more in self.chips:
            cw=self._chip_w(text)
            if x+cw>self.width and row:
                row=[]; rows.append(row); x=0
            row.append((text,cw,is_more)); x+=cw+5
        self._rows=rows
        row_h=self.fsize+9
        self._h=len(rows)*row_h+(len(rows)-1)*4
        return self.width, self._h

    def draw(self):
        c=self.canv; row_h=self.fsize+9
        y=self._h-row_h
        for row in self._rows:
            x=0
            for text,cw,is_more in row:
                fg=C['ai'] if is_more else C['dim']
                bg=C['ai_t'] if is_more else C['bg']
                c.setFillColor(bg); c.roundRect(x,y,cw-5,row_h-4,(row_h-4)/2,fill=1,stroke=0)
                c.setFillColor(fg); c.setFont('Helvetica',self.fsize)
                c.drawString(x+7,y+(row_h-4)/2-self.fsize*0.36,text)
                x+=cw
            y-=row_h+4

class IconBadge(Flowable):
    """White disc with a small vector glyph inside — used in the verdict hero."""
    def __init__(self, level, d=15*mm):
        super().__init__(); self.level=level; self.d=d
    def wrap(self, aw, ah): return self.d, self.d
    def draw(self):
        c=self.canv; r=self.d/2
        c.setFillColor(colors.white); c.circle(r, r, r, stroke=0, fill=1)
        ICON_FN.get(self.level, _icon_bang)(c, r, r, r*0.78, LEVEL_COLOR.get(self.level, C['dim']))

class Badge(Flowable):
    """Small rounded pill badge, e.g. CRITICAL / WARNING / PASS / NOTE."""
    def __init__(self, text, color, tint, fsize=7.4):
        super().__init__(); self.text=text; self.color=color; self.tint=tint; self.fsize=fsize
        self.h=14.5; self.w=stringWidth(text,'Helvetica-Bold',fsize)+11
    def wrap(self, aw, ah): return self.w, self.h
    def draw(self):
        c=self.canv
        c.setFillColor(self.tint); c.roundRect(0,0,self.w,self.h,self.h/2,fill=1,stroke=0)
        c.setFillColor(self.color); c.setFont('Helvetica-Bold', self.fsize)
        c.drawCentredString(self.w/2, self.h/2-self.fsize*0.36, self.text)

# ---------------------------------------------------------------- generic rounded panel

class RoundedPanel(Flowable):
    """Rounded rectangle background (+ optional left accent bar) stacking child flowables."""
    def __init__(self, children, width, fill=None, radius=7, pad=PAD, gap=4,
                 left_accent=None, accent_w=ACCENT, min_height=None, stroke=None):
        super().__init__()
        self.children=children; self.width=width; self.fill=fill; self.radius=radius
        self.pad=pad; self.gap=gap; self.left_accent=left_accent; self.accent_w=accent_w
        self.min_height=min_height; self.stroke=stroke; self._h=None

    def _cw(self):
        return self.width - 2*self.pad - (self.accent_w if self.left_accent else 0)

    def wrap(self, aw, ah):
        cw=self._cw(); total=0
        for i,f in enumerate(self.children):
            _,fh=f.wrap(cw, ah); total += fh + (self.gap if i>0 else 0)
        h=total+2*self.pad
        if self.min_height: h=max(h,self.min_height)
        self._h=h
        return self.width, h

    def draw(self):
        c=self.canv; h=self._h or (2*self.pad)
        c.saveState()
        if self.fill is not None: c.setFillColor(self.fill)
        if self.stroke is not None: c.setStrokeColor(self.stroke); c.setLineWidth(0.6)
        c.roundRect(0,0,self.width,h,self.radius,
                    fill=1 if self.fill is not None else 0,
                    stroke=1 if self.stroke is not None else 0)
        if self.left_accent:
            c.setFillColor(self.left_accent)
            c.roundRect(0,0,self.accent_w+self.radius,h,self.radius,fill=1,stroke=0)
            c.setFillColor(self.fill if self.fill is not None else colors.white)
            c.rect(self.accent_w,0,self.radius+0.3,h,fill=1,stroke=0)
        cw=self._cw(); extra=self.accent_w if self.left_accent else 0
        x=self.pad+extra
        heights=[f.wrap(cw,h)[1] for f in self.children]
        content_h=sum(heights)+self.gap*max(0,len(self.children)-1)
        y = self.pad + (h - 2*self.pad - content_h)/2 + content_h if self.min_height else h-self.pad
        for f,fh in zip(self.children,heights):
            y-=fh; f.drawOn(c,x,y); y-=self.gap
        c.restoreState()

# ---------------------------------------------------------------- known IFC-export quirks
# Generic, data-driven, and file-agnostic: keyed by authoring-tool name (matched
# case-insensitively against whatever this model's own STEP header reports), never
# hardcoded to a specific project. Renders nothing for a tool not in this table rather
# than guessing — only add an entry once the quirk is independently verifiable.
EXPORT_QUIRKS = {
    'revit': "Autodesk Revit's IFC exporter can mark certain categories (e.g. curtain-wall "
             "glazing) as load-bearing by default unless a family's structural usage is set "
             "explicitly — a known export quirk worth ruling out before assuming a modelling error.",
}

def _export_quirk(authoring_application):
    if not authoring_application: return None
    low = authoring_application.lower()
    for key, note in EXPORT_QUIRKS.items():
        if key in low: return note
    return None

def bare_table(cells, widths, valign='MIDDLE'):
    t=Table([cells], colWidths=widths)
    t.setStyle(TableStyle([('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),0),
                           ('TOPPADDING',(0,0),(-1,-1),0),('BOTTOMPADDING',(0,0),(-1,-1),0),
                           ('VALIGN',(0,0),(-1,-1),valign)]))
    return t

# ---------------------------------------------------------------- composite components

def masthead(source, generated, provenance=None):
    tag = Badge('PROOF OF CONCEPT', colors.HexColor('#9fb0c4'), colors.HexColor('#26344a'), fsize=6.6)
    title_row = bare_table([Paragraph('IFC COMPLIANCE AUDIT REPORT', ST['mast_title']), tag],
                           [CW-2*PAD-tag.w, tag.w], valign='TOP')
    sub = Paragraph(f"Source model: <b>{source}</b> &nbsp;·&nbsp; Generated {generated}", ST['mast_sub'])
    children=[title_row, sub]
    p=provenance or {}
    bits=[]
    if p.get('authoring_application'): bits.append(f"authored in {p['authoring_application']}")
    if p.get('export_timestamp'): bits.append(f"exported {p['export_timestamp'][:10]}")
    if bits:
        children.append(Paragraph(f"File provenance (from the model's own STEP header, not the current filename): "
                                   f"{', '.join(bits)}.", ST['mast_sub']))
        why = ("Why this matters: this timestamp is the audit's baseline — proof of exactly which "
               "version of the model was checked, so a later claim of “already fixed” can be verified "
               "against the right file. The authoring tool matters too: different BIM platforms have "
               "their own IFC-export defaults, which helps tell a software artifact apart from a genuine "
               "modelling error.")
        quirk = _export_quirk(p.get('authoring_application'))
        if quirk: why += f" For example: {quirk}"
        children.append(Paragraph(why, ST['mast_why']))
    return RoundedPanel(children, CW, fill=C['ink'], radius=9, pad=12, gap=5)

def method_note(title, text):
    """Neutral 'how to read this' explainer — visually distinct from AI (blue) and
    rule-engine (slate) findings so it never reads as a finding itself."""
    return RoundedPanel([Paragraph(title.upper(), ST['note_title']), Paragraph(text, ST['note_body'])],
                        CW, fill=C['bg'], left_accent=C['slate'], radius=6, pad=PAD, gap=3)

def hero_banner(level, headline, subline):
    icon = IconBadge(level, d=15*mm)
    text = RoundedPanel([Paragraph(headline, ST['hero_head']), Paragraph(subline, ST['hero_sub'])],
                        CW-2*12-15*mm-8, fill=None, pad=0, gap=2)
    row = bare_table([icon, text], [15*mm, CW-2*12-15*mm])
    return RoundedPanel([row], CW, fill=LEVEL_COLOR.get(level, C['dim']), radius=10, pad=12, min_height=30*mm)

def stat_card(number, label, width, accent, hexcolor):
    return RoundedPanel([Paragraph(f"<font color='{hexcolor}'>{number}</font>", ST['kpi_num']),
                         Paragraph(label.upper(), ST['kpi_label'])],
                        width, fill=colors.white, stroke=C['line'], left_accent=accent,
                        radius=6, pad=10, gap=2, min_height=25*mm)

def kpi_row(nf, nw, ne, nai):
    w=(CW-3*GAP)/4
    cells=[stat_card(nf,'Critical Failures',w,C['fail'],HEX['fail']),
           stat_card(nw,'Warnings',w,C['warn'],HEX['warn']),
           stat_card(ne,'Elements Audited',w,C['ink'],HEX['ink']),
           stat_card(nai,'AI-Reasoned Findings',w,C['ai'],HEX['ai'])]
    t=Table([cells], colWidths=[w,w,w,w])
    t.setStyle(TableStyle([('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),GAP),
                           ('RIGHTPADDING',(3,0),(3,0),0),('TOPPADDING',(0,0),(-1,-1),0),
                           ('BOTTOMPADDING',(0,0),(-1,-1),0)]))
    return t

def compare_card(label, number, sub, width, bg):
    return RoundedPanel([Paragraph(label, ST['cmp_label']), Paragraph(str(number), ST['cmp_num']),
                        Paragraph(sub, ST['cmp_sub'])],
                        width, fill=bg, radius=9, pad=12, gap=3, min_height=32*mm)

def compare_row(rule_n, ai_n):
    w=(CW-GAP)/2
    left = compare_card('AI REASONING &middot; Claude', ai_n,
                         'Judgement on everything the rules can&#8217;t see', w, C['ai'])
    right = compare_card('RULE ENGINE &middot; deterministic', rule_n,
                        'Fixed checks: doors, spaces, walls, windows + level association on every element', w, C['slate'])
    t=Table([[left,right]], colWidths=[w,w])
    t.setStyle(TableStyle([('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),GAP),
                          ('RIGHTPADDING',(1,0),(1,0),0),('TOPPADDING',(0,0),(-1,-1),0),
                          ('BOTTOMPADDING',(0,0),(-1,-1),0),('VALIGN',(0,0),(-1,-1),'TOP')]))
    return t

def _readiness_color(pct):
    if pct is None: return C['dim']
    if pct < 30: return C['fail']
    if pct < 70: return C['warn']
    return C['ok']

def readiness_row(digital_twin, embodied_carbon):
    w=(CW-GAP)/2
    def card(label, data, noun):
        if data is None:
            return compare_card(label, 'N/A', f'No {noun} in this model to check', w, C['dim'])
        pct=data['score_pct']; missing=data['total_count']-data['ready_count']
        sub=f"{data['ready_count']} of {data['total_count']} {noun} carry real data — {missing} do not"
        return compare_card(label, f"{pct:.0f}%", sub, w, _readiness_color(pct))
    left = card('DIGITAL TWIN READINESS &middot; COBie/FM', digital_twin, 'assets')
    right = card('EMBODIED CARBON DATA &middot; GWP/EPD', embodied_carbon, 'structural elements')
    t=Table([[left,right]], colWidths=[w,w])
    t.setStyle(TableStyle([('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),GAP),
                          ('RIGHTPADDING',(1,0),(1,0),0),('TOPPADDING',(0,0),(-1,-1),0),
                          ('BOTTOMPADDING',(0,0),(-1,-1),0),('VALIGN',(0,0),(-1,-1),'TOP')]))
    return t

def lane_header(label, count_text, bg):
    lbl=Paragraph(label, ST['lane_head']); cnt=Paragraph(count_text, ST['lane_count'])
    row=bare_table([lbl,cnt],[CW-2*10-70,70], valign='MIDDLE')
    return RoundedPanel([row], CW, fill=bg, radius=6, pad=10)

DIAGRAM_SIZE = 26*mm
ST_CAPTION = style('cap', fontName='Helvetica-Oblique', fontSize=6.7, leading=8.5, alignment=1)

def _pick_element(ids, geom_index, rotate_by):
    """When a finding names several elements, don't always show the first one —
    rotate by this card's own position among the findings being rendered, so N
    findings sharing the same group of elements cycle through all of them
    (guaranteed spread, not left to hash luck) rather than repeating one image."""
    if not ids: return None, None
    start = rotate_by % len(ids)
    order = ids[start:] + ids[:start]
    for eid in order:
        g = geom_index.get(str(eid))
        if g: return eid, g
    return None, None

def finding_card(f, diagram_model=None, element_names=None, rotate_by=0):
    level=f.get('level','info'); color=LEVEL_COLOR.get(level,C['dim']); tint=LEVEL_TINT.get(level,C['bg'])
    badge=Badge(LEVEL_BADGE.get(level,'NOTE'), color, tint)
    content_w = CW-2*PAD-ACCENT
    show_diagram = diagram_model is not None and 'element_ids' in f
    if show_diagram:
        shown_id, geom = _pick_element(f.get('element_ids') or [], diagram_model.get('element_geom',{}), rotate_by)
        diagram=ElementDiagram(geom, DIAGRAM_SIZE, color, tint)
        cap_text = (element_names or {}).get(str(shown_id)) if shown_id is not None else None
        cap_style = ParagraphStyle('cap_i', parent=ST_CAPTION, textColor=C['dim'])
        diagram_col = [diagram]
        if cap_text:
            diagram_col.append(Spacer(1,2))
            diagram_col.append(Paragraph(f"shown: {cap_text}", cap_style))
        diagram_stack = RoundedPanel(diagram_col, DIAGRAM_SIZE, fill=None, pad=0, gap=0)
        text_w = content_w - DIAGRAM_SIZE - 10
    else:
        text_w = content_w
    title=Paragraph(f['title'], ST['card_title'])
    head=bare_table([title,badge], [text_w-badge.w-6, badge.w], valign='MIDDLE')
    body=Paragraph(f['detail'], ST['card_body'])
    text_children=[head,body]
    if f.get('affected'):
        text_children.append(Paragraph('AFFECTED', ST['chip_label']))
        text_children.append(ChipList(f['affected'], text_w))
    text_stack=RoundedPanel(text_children, text_w, fill=None, pad=0, gap=5)
    if show_diagram:
        row=bare_table([diagram_stack,text_stack], [DIAGRAM_SIZE+10, text_w], valign='TOP')
        return RoundedPanel([row], CW, fill=colors.white, stroke=C['line'],
                            left_accent=color, radius=6, pad=PAD, gap=5)
    return RoundedPanel(text_children, CW, fill=colors.white, stroke=C['line'],
                        left_accent=color, radius=6, pad=PAD, gap=5)

def empty_card(message):
    icon=IconBadge('ok', d=9*mm)
    text=Paragraph(message, ST['empty'])
    row=bare_table([icon,text],[9*mm, CW-2*PAD-9*mm-6])
    return RoundedPanel([row], CW, fill=C['ok_t'], radius=6, pad=PAD)

def callout(text):
    return RoundedPanel([Paragraph(text, ST['callout'])], CW, fill=C['ai_t'],
                        left_accent=C['ai'], radius=6, pad=PAD)

# ---------------------------------------------------------------- data shaping

PLURAL_OVERRIDE={'stairflight':'stair flights','flowsegment':'flow segments','sanitary':'sanitary fixtures'}
def _plural_kind(kind, n):
    if n==1: return kind
    return PLURAL_OVERRIDE.get(kind, kind+'s')

def group_findings(items, element_kinds=None):
    """Collapse repeated same-issue findings (e.g. 4 walls with no FireRating, or 12 bad meshes)
    into one representative card, so the report reads as issues-to-fix, not a row per instance.
    The list of affected elements is kept as its own field (rendered as tags), never crammed
    into the detail paragraph as a run-on 'Affected: a; b; c...' sentence."""
    element_kinds=element_kinds or {}
    groups=defaultdict(list)
    for f in items: groups[(f['level'], f['detail'])].append(f)
    out=[]
    for (level,detail), members in groups.items():
        if len(members)==1:
            out.append(members[0]); continue
        merged_ids=[eid for m in members for eid in (m.get('element_ids') or [])]
        kinds={element_kinds[str(eid)] for eid in merged_ids if str(eid) in element_kinds}
        noun=_plural_kind(next(iter(kinds)), len(members)) if len(kinds)==1 else 'elements'
        titles=[m['title'] for m in members]
        parts=[t.rsplit(' — ',1) for t in titles]
        if all(len(p)==2 for p in parts):
            prefixes=[p[0] for p in parts]; suffixes=[p[1] for p in parts]
            if len(set(suffixes))==1:
                out.append({'level':level,'title':f"{len(members)} {noun} — {suffixes[0]}",
                            'detail':detail,'affected':prefixes,'element_ids':merged_ids})
                continue
            if len(set(prefixes))==1:
                nums=[int(m.group(1)) for s in suffixes for m in [re.search(r'(\d+)',s)] if m]
                unit_m=re.search(r'\d+\s*(.+)$', suffixes[0]); unit=unit_m.group(1) if unit_m else ''
                extra=f" {len(members)} instances, {sum(nums):,} total {unit}, worst single instance {max(nums):,} {unit}." if nums else ''
                out.append({'level':level,'title':f"{prefixes[0]} — {len(members)} instances",
                            'detail':detail+extra,'element_ids':merged_ids})
                continue
        out.append({'level':level,'title':f"{titles[0]} (+{len(members)-1} more like this)",'detail':detail,'element_ids':merged_ids})
    order={'fail':0,'warn':1,'ok':2,'info':3}
    out.sort(key=lambda f: order.get(f['level'],4))
    return out

# ---------------------------------------------------------------- page chrome (footer + page numbers)

class NumberedCanvas(Canvas):
    def __init__(self, *a, **kw):
        Canvas.__init__(self, *a, **kw); self._pages=[]
    def showPage(self):
        self._pages.append(dict(self.__dict__)); self._startPage()
    def save(self):
        total=len(self._pages)
        for state in self._pages:
            self.__dict__.update(state); self._draw_page_number(total); Canvas.showPage(self)
        Canvas.save(self)
    def _draw_page_number(self, total):
        self.setFont('Helvetica', 7.2); self.setFillColor(C['dim'])
        self.drawRightString(PAGE_W-MARGIN, 9*mm, f"Page {self.getPageNumber()} of {total}")

def draw_footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(C['line']); canvas.setLineWidth(0.6)
    canvas.line(MARGIN, 14*mm, PAGE_W-MARGIN, 14*mm)
    canvas.setFont('Helvetica', 7.2); canvas.setFillColor(C['dim'])
    canvas.drawString(MARGIN, 9*mm, "AI IFC Auditor (POC) — deterministic rule engine + AI-reasoned findings. "
                                     "Not a substitute for sign-off by a qualified fire / structural engineer.")
    canvas.restoreState()

# ---------------------------------------------------------------- build

def build(audit_path='audit.json', model_path='model.json', facts_path='facts.json', out='audit-report.pdf'):
    a=json.load(open(audit_path, encoding='utf-8'))
    try: model=json.load(open(model_path, encoding='utf-8'))
    except FileNotFoundError: model=None
    try:
        facts_elements=json.load(open(facts_path, encoding='utf-8'))['elements']
        element_names={str(e['id']):e['name'] for e in facts_elements}
        element_kinds={str(e['id']):e['kind'] for e in facts_elements}
    except FileNotFoundError:
        element_names={}; element_kinds={}
    rf=a.get('rule_findings', a.get('findings', [])); af=a.get('ai_findings', [])
    nf=sum(1 for f in rf+af if f['level']=='fail')
    nw=sum(1 for f in rf+af if f['level']=='warn')
    ne=sum(a.get('element_counts', {}).values())
    ai_real=[f for f in af if f['level'] in ('fail','warn','ok')]
    ai_notes=[f for f in af if f['level']=='info']
    rf_real=[f for f in rf if f['level'] in ('fail','warn','ok')]
    rf_notes=[f for f in rf if f['level']=='info']

    v=a.get('verdict','')
    level = 'fail' if v.startswith('❌') else 'warn' if v.startswith('⚠') else 'ok'
    headline = {'fail':'NOT COMPLIANT','warn':'REVIEW NEEDED','ok':'PASSED'}[level]
    def plural(n, word): return f"{n} {word}{'s' if n!=1 else ''}"
    if level=='ok':
        subline = f"No issues found across {plural(ne,'element')} audited."
    else:
        parts=[plural(nf,'critical failure')] if nf else []
        parts+=[plural(nw,'warning')] if nw else []
        subline = " · ".join(parts) + f" across {plural(ne,'element')} audited."

    doc=SimpleDocTemplate(out, pagesize=A4, topMargin=MARGIN, bottomMargin=18*mm,
                          leftMargin=MARGIN, rightMargin=MARGIN, title='IFC Audit Report')
    S=[]
    now=datetime.datetime.now().strftime('%d %b %Y, %H:%M')
    S.append(masthead(a.get('source','?'), now, a.get('provenance'))); S.append(Spacer(1,10))
    S.append(hero_banner(level, headline, subline)); S.append(Spacer(1,9))
    S.append(kpi_row(nf, nw, ne, len(ai_real))); S.append(Spacer(1,7))
    S.append(method_note("Why the breakdown below matters",
        "Each finding names the exact element family and count — a punch-list a BIM manager can act on, "
        "not just “something's wrong.” Anything outside the elements-audited count above wasn't tested."))
    S.append(Spacer(1,9))
    S.append(readiness_row(a.get('digital_twin_readiness'), a.get('embodied_carbon_readiness')))
    S.append(Spacer(1,7))
    S.append(method_note("Why Digital Twin & carbon readiness matter",
        "An owner needs more than a 3D model: FM systems need each asset's identity and warranty data, "
        "and ESG reporting needs each structural element's carbon footprint. Missing either means costly "
        "manual work after handover."))
    S.append(Spacer(1,9))
    S.append(compare_row(len(rf_real), len(ai_real))); S.append(Spacer(1,4))
    ue=[e['kind'] for e in a.get('unruled_elements',[])]
    if ue and len(ai_real)>0 and len(rf_real)==0:
        S.append(Paragraph("Same file. The rule engine has no checks for these element types — "
                 "every finding on the left came from reasoning, not a fixed checklist.", ST['empty']))
    S.append(Spacer(1,12))

    if af:
        ai_cards=[finding_card(f, diagram_model=model, element_names=element_names, rotate_by=i)
                  for i,f in enumerate(group_findings(ai_real, element_kinds))]
        head = lane_header('AI REASONING  ·  Claude, no rule needed', f"{len(ai_real)} finding(s)", C['ai'])
        if ai_cards:
            S.append(KeepTogether([head, Spacer(1,6), ai_cards[0]]))
            for card in ai_cards[1:]: S.append(Spacer(1,5)); S.append(card)
        else:
            S.append(head)
        for f in ai_notes:
            S.append(Spacer(1,5)); S.append(callout(f['detail']))
        S.append(Spacer(1,8))

    rule_cards = ([empty_card('No rule-based issues on this model — or no deterministic rule exists yet '
                              'for the element types it contains. See AI Reasoning above.')]
                  if not rf_real else [finding_card(f) for f in group_findings(rf_real, element_kinds)])
    head = lane_header('RULE ENGINE  ·  deterministic Python', f"{len(rf_real)} finding(s)", C['slate'])
    S.append(KeepTogether([head, Spacer(1,6), rule_cards[0]]))
    for card in rule_cards[1:]: S.append(Spacer(1,5)); S.append(card)
    for f in rf_notes:
        S.append(Spacer(1,5)); S.append(callout(f['detail']))

    doc.build(S, onFirstPage=draw_footer, onLaterPages=draw_footer, canvasmaker=NumberedCanvas)
    print("Wrote", out)

if __name__=='__main__':
    build(out=sys.argv[1] if len(sys.argv)>1 else 'audit-report.pdf')
