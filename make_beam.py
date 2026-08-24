"""Generates a structural beam + duct IFC with NO fire/space/wall data,
so the rule engine has nothing to check — the AI must reason instead."""
import datetime
def g(n):
    import string
    ch=string.digits+string.ascii_uppercase+string.ascii_lowercase+'_$'
    s=''
    for _ in range(22): s=ch[n%64]+s; n//=64
    return s
ts=datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')
L=[]
a=L.append
a("ISO-10303-21;");a("HEADER;")
a("FILE_DESCRIPTION(('ViewDefinition [ReferenceView]'),'2;1');")
a("FILE_NAME('structural-beam.ifc','%s',('Rushabh'),('AuditorPOC'),'AuditorPOC','AuditorPOC','');"%ts)
a("FILE_SCHEMA(('IFC4'));");a("ENDSEC;");a("DATA;")
a("#1=IFCPERSON($,'Doshi','Rushabh',$,$,$,$,$);")
a("#2=IFCORGANIZATION($,'AuditorPOC',$,$,$);")
a("#3=IFCPERSONANDORGANIZATION(#1,#2,$);")
a("#4=IFCAPPLICATION(#2,'1.0','AuditorPOC','AP');")
a("#5=IFCOWNERHISTORY(#3,#4,$,.ADDED.,$,$,$,0);")
a("#6=IFCCARTESIANPOINT((0.,0.,0.));")
a("#7=IFCDIRECTION((0.,0.,1.));a")
a("#8=IFCDIRECTION((1.,0.,0.));")
a("#9=IFCAXIS2PLACEMENT3D(#6,#7,#8);")
a("#10=IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#9,$);")
a("#11=IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.);")
a("#13=IFCUNITASSIGNMENT((#11));")
a("#14=IFCPROJECT('%s',#5,'Structural Frame',$,$,$,$,(#10),#13);"%g(14))
a("#15=IFCLOCALPLACEMENT($,#9);")
a("#17=IFCBUILDING('%s',#5,'Frame Building',$,$,#15,$,$,.ELEMENT.,$,$,$);"%g(17))
a("#18=IFCBUILDINGSTOREY('%s',#5,'Level 3',$,$,#15,$,$,.ELEMENT.,9000.);"%g(18))
a("#21=IFCRELAGGREGATES('%s',#5,$,$,#17,(#18));"%g(21))
# Beam geometry: a simple extruded I-ish box, 6000mm long
a("#30=IFCCARTESIANPOINT((0.,0.));")
a("#31=IFCCARTESIANPOINT((0.,300.));")
a("#32=IFCCARTESIANPOINT((200.,300.));")
a("#33=IFCCARTESIANPOINT((200.,0.));")
a("#34=IFCPOLYLINE((#30,#31,#32,#33,#30));")
a("#35=IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,'beam',#34);")
a("#36=IFCEXTRUDEDAREASOLID(#35,#9,#8,6000.);")
a("#37=IFCSHAPEREPRESENTATION(#10,'Body','SweptSolid',(#36));")
a("#38=IFCPRODUCTDEFINITIONSHAPE($,$,(#37));")
# BEAM with almost no properties (deliberately thin — the point of the demo)
a("#40=IFCBEAM('%s',#5,'Primary Beam B1',$,$,#15,#38,$,.BEAM.);"%g(40))
# a couple of harmless props but NOTHING structural/fire
a("#41=IFCPROPERTYSINGLEVALUE('Span','Span',IFCLENGTHMEASURE(6000.),$);")
a("#42=IFCPROPERTYSINGLEVALUE('Reference','Reference',IFCIDENTIFIER('B1'),$);")
a("#43=IFCPROPERTYSET('%s',#5,'Pset_BeamCommon',$,(#41,#42));"%g(43))
a("#44=IFCRELDEFINESBYPROPERTIES('%s',#5,$,$,(#40),#43);"%g(44))
# A duct segment, also unruled
a("#50=IFCFLOWSEGMENT('%s',#5,'Supply Duct D1',$,$,#15,$,$);"%g(50))
a("#51=IFCPROPERTYSINGLEVALUE('Reference','Reference',IFCIDENTIFIER('D1'),$);")
a("#52=IFCPROPERTYSET('%s',#5,'Pset_FlowSegment',$,(#51));"%g(52))
a("#53=IFCRELDEFINESBYPROPERTIES('%s',#5,$,$,(#50),#52);"%g(53))
a("#60=IFCRELCONTAINEDINSPATIALSTRUCTURE('%s',#5,$,$,(#40,#50),#18);"%g(60))
a("ENDSEC;");a("END-ISO-10303-21;")
open('structural-beam.ifc','w').write("\n".join(L))
print("structural-beam.ifc written")
