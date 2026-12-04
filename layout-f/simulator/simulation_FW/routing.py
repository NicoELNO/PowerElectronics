"""Bind released Group 15 fixture elements to the Layout F geometry. SI internally."""
import re
from we_hcf import network, winding_measurements
from calibration import bind

PREFIX={"f":1e-15,"p":1e-12,"n":1e-9,"u":1e-6,"m":1e-3,"k":1e3,"meg":1e6,"g":1e9}
def value(token):
    m=re.fullmatch(r"([-+.\deE]+)([a-z]*)",token.lower())
    return float(m[1])*PREFIX.get(m[2],1)

def apply(deck,p):
    deck=bind(deck,p.get("precision_tolerance",False))
    br=p.get("bridge_delta",{})
    dr=br.get("R_ohm",0);dl=br.get("L_H",0)
    if dr:
        deck=deck.replace("0.0763221259597",f"{.0763221259597+dr:.14g}")
    if dl:
        deck=re.sub(r"^(Lleak \S+ \S+) (\S+)",lambda m:m[1]+" "+f"{value(m[2])+dl:.14g}",deck,flags=re.M|re.I)
    if "Binput bus 0" in deck:
        # Post-READY envelope has no switching harmonics and begins with all
        # input capacitors charged. Use the same reduced-order front end as
        # the handoff for this 0.915 s model. Full extracted ESL is exercised
        # separately at six switched startup windows and in the cold plug.
        deck=re.sub(r"^Dguardcatch raw j1 DESTR\n\.model DESTR[^\n]*\n","",deck,flags=re.M)
        guard_l=1.486e-6 if p.get("manufacturer_guard_model") else 1.5e-6
        for name,val in (("Rguard",p["guard_mohm"]*.001),("Rinput",p["filter_mohm"]*.001),("Rbypass",p["bypass_mohm"]*.001),("Lguard",guard_l+p["connector_loop_nh"]*1e-9),("Linput",6.8e-6+p["filter_loop_nh"]*1e-9)):
            deck=re.sub(r"^("+name+r" \S+ \S+) \S+",lambda m:m[1]+" "+f"{val:.12g}",deck,flags=re.M)
        return deck.replace("\n","\n* FW reduced-order startup envelope; board SHA256 "+p["board_sha256"]+"\n",1)
    lines=deck.splitlines()
    def elem(name):
        return next((x.split() for x in lines if x.lower().startswith(name.lower()+" ")),[])
    def remove(name):
        lines[:]=[x for x in lines if not x.lower().startswith(name.lower()+" ")]
    def setval(name,val):
        for i,line in enumerate(lines):
            a=line.split()
            if a and a[0].lower()==name.lower():
                a[3]=f"{val:.12g}"
                lines[i]=" ".join(a)
    def series(name,newname,ind,index=1):
        for i,line in enumerate(lines):
            a=line.split()
            if a and a[0].lower()==name.lower():
                node=a[index]; a[index]=newname+"_n"
                lines[i]=" ".join(a)+"\n"+f"{newname} {node} {a[index]} {max(ind,1e-5)*1e-9:.12g}"
                break
    def addval(name,delta):
        a=elem(name)
        if a:setval(name,value(a[3])+delta)
    def topology():
        # The archived steady fixtures placed a fixed QB1 drop before the
        # bypass. Put QB1 after RPRE and the pair, as wired on the board.
        for key in ("Vqdrop","Vqb1"):
            a=elem(key)
            pre=elem("Rprebranch")
            if not (a and pre): continue
            assert a[2]==pre[1],(a,pre)
            for i,line in enumerate(lines):
                b=line.split()
                if not b:continue
                if b[0].lower() in ("rbypass","rbypass1","rbypassroute","lbypass","rprebranch"): 
                    b[1:3]=[a[1] if n==pre[1] else "f_feed" if n==pre[2] else n for n in b[1:3]]
                    lines[i]=" ".join(b)
                elif b[0].lower()==key.lower():
                    b[1:3]=["f_feed",pre[2]];lines[i]=" ".join(b)
            # Old power probes used PM-to-PA; reference actual switched branch.
            for i,line in enumerate(lines):
                if "let by_ploss" in line:
                    lines[i]=f"let by_ploss=i(Lr_bypass)^2*{p['bypass_mohm']*.001:.12g}"
                elif line.lower().startswith(".save "):
                    lines[i]=re.sub(r"\bv\("+re.escape(pre[1])+r"\)",f"v({a[1]}) v(f_feed)",line,flags=re.I)
                    if "v(f_feed)" not in lines[i]:lines[i]+=" v(f_feed) v("+a[1]+")"
                    if elem("Rbypass1"):lines[i]+=" i(Lr_bypass)"
            break
    topology()
    if elem("Rbypass1"):
        setval("Rbypass1",.0023);setval("Rbypass2",.0023)
        setval("Rbypassroute",(p["bypass_mohm"]-4.6)*.001)
        series("Rbypassroute","Lr_bypass",p["bypass_loop_nh"])
    if elem("Rbypass"):
        setval("Rbypass",p["bypass_mohm"]*.001)
        if elem("Lbypass"):setval("Lbypass",p["bypass_loop_nh"]*1e-9)
        else:series("Rbypass","Lr_bypass",p["bypass_loop_nh"])
    if elem("Bby") or elem("Rweld"):
        # Nonlinear control expressions refer to device terminals separately.
        for i,line in enumerate(lines):
            if line.startswith("Bby raw feed "):
                lines[i]=line.replace("Bby raw feed","Bby f_by feed").replace("v(raw,feed)","v(f_by,feed)")+"\nLr_bypass raw f_by "+str(p["bypass_loop_nh"]*1e-9)
        if elem("Rweld"):series("Rweld","Lr_bypass",p["bypass_loop_nh"])
    # Connector path and catch loop are separate from the cable. Define PCB
    # parasitics at the terminals of the lumped components in each fixture.
    guard_nodes=network(lines,p,value)
    for d in ("Drec","Dfly","Dguardcatch"):
        diode=elem(d)
        if diode and guard_nodes and diode[2]==guard_nodes[0]:
            for i,line in enumerate(lines):
                if line.lower().startswith(d.lower()+" "):
                    diode[2]="fw_lcon_pad1";lines[i]=" ".join(diode);break
        series(d,"Lcatch_pcb",p["catch_loop_nh"])
    for r in ("Rfilt","Rchoke","Rinput"):setval(r,p["filter_mohm"]*.001)
    if elem("Rfilter") and elem("Rfilter")[1:3]==["x","bus"]:setval("Rfilter",p["filter_mohm"]*.001)
    for l in ("Lfilt","Lchoke","Linput","Lfilter"):
        if elem(l):addval(l,p["filter_loop_nh"]*1e-9)
    mutual=p["common_return_nh"]
    film_r=[v*.001 for v in p.get("film_trace_mohm",[0]*3)]
    matrix=p.get("film_pcb_matrix_nh")
    if matrix:
        # Positive-reference currents run from PA through each R/C to AGND.
        # Use full PCB PEEC matrix, with component ESL uncoupled.
        links=[f"Kpcb{i}{j} Lpad{i} Lpad{j} {matrix[i][j]/(matrix[i][i]*matrix[j][j])**.5:.12g}" for i,j in ((0,1),(0,2),(1,2))]
    else:links=[]
    if elem("Cfilm0"):
        if matrix:
            upstream=elem("Lcommon")[1];remove("Lcommon")
            lines=[line.replace(" film_star ",f" {upstream} ") for line in lines]
            lines[1:1]=links
        else:setval("Lcommon",max(mutual,1e-5)*1e-9)
        for k in range(3):
            setval("Lpad"+str(k),(matrix[k][k] if matrix else p["film_loop_nh"][k])*1e-9)
            addval("Rloss"+str(k),film_r[k])
            # Preserve the physical foil uncertainty in the archived stress
            # fixtures (5 to 40 nH); nominal is the routed extraction allowance.
            old=elem("Lfoil"+str(k)); prev=value(old[3])*1e9
            foil=p["film_component_esl_nh"][k] if abs(prev-12)<.001 else 18.+(min(40.,max(5.,prev))-5.)*27./35.
            setval("Lfoil"+str(k),foil*1e-9)
    else:
        sets=[("Cfilm","Rfilm","Lfilm"),("Cfilm","Rfilmp",None),("Cf","Rd","Lf")]
        for cname,rname,lname in sets:
            c=elem(cname);r=elem(rname)
            if not (c and r):continue
            base="pa"
            cr=value(c[3])/3;rr=value(r[3])*3
            tail=" ".join(c[4:])
            remove(cname);remove(rname)
            if lname:remove(lname)
            # Each physical damper is in series with its own film; Rfilm
            # includes component ESR. Preserve 30/33 uF bank corner and IC.
            new=[]
            for k,(lp,lf) in enumerate(zip(p["film_loop_nh"],p["film_component_esl_nh"])):
                gnd="0" if matrix else "freturn"
                new += [f"Lpad{k} {base} f{k}b {(matrix[k][k] if matrix else lp)*1e-9:.12g}",f"Lfilm{k} f{k}b f{k}r {lf*1e-9:.12g}",f"Rfilm{k} f{k}r f{k}c {rr+film_r[k]:.12g}",f"Cfilm{k} f{k}c {gnd} {cr:.12g} {tail}"]
            if matrix:new.extend(links)
            else:new.append(f"Lshared freturn 0 {max(mutual,1e-5)*1e-9:.12g}")
            lines[1:1]=new
            break
    # For the cold plug model, package capacitances and the two body diodes
    # are part of the OFF bypass branch, with board L in series on both ends.
    if elem("Dbody1") and elem("Dbody2"):
        for i,line in enumerate(lines):
            a=line.split()
            if not a or a[0].lower().startswith((".","*")):continue
            if re.match(r"(dbody|dgd|bds|bgd|cds|cgd|eds|egd|vsengate)",a[0],re.I):
                for j in (1,2,3,4):
                    if j<len(a) and a[j] in ("raw","feed"):a[j]="f_off_"+a[j]
                lines[i]=re.sub(r"v\((raw|feed)(?=[,)])",r"v(f_off_\1"," ".join(a),flags=re.I)
        lines[1:1]=[f"Loffpcb{j} {n} f_off_{n} {p['bypass_loop_nh']*.5e-9:.12g}" for j,n in enumerate(("raw","feed"))]
    if matrix:
        # A foil, its damping resistor and the PCB series inductance carry
        # identical branch current. Eliminate the three unobservable internal
        # series-inductor states without changing the terminal Z matrix.
        refs=[]
        for k in range(3):
            pad=elem("Lpad"+str(k));foil=elem("Lfoil"+str(k)) or elem("Lfilm"+str(k))
            if not (pad and foil):continue
            if elem("Lfoil"+str(k)):
                # Rloss connects the pad and foil; remove only the series
                # pad inductance, retaining every resistance and initial C.
                rr=elem("Rloss"+str(k));assert rr[1]==pad[2]
                for i,line in enumerate(lines):
                    if line.lower().startswith(rr[0].lower()+" "):
                        rr[1]=pad[1];lines[i]=" ".join(rr)
            else:
                for i,line in enumerate(lines):
                    if line.lower().startswith(foil[0].lower()+" "):
                        foil[1]=pad[1];lines[i]=" ".join(foil)
            total=(value(pad[3])+value(foil[3]))*1e9
            setval(foil[0],total*1e-9);remove(pad[0]);refs.append((foil[0],total))
        if len(refs)==3:
            for i,j in ((0,1),(0,2),(1,2)):
                name=f"Kpcb{i}{j}";remove(name)
                lines.insert(1,f"{name} {refs[i][0]} {refs[j][0]} {matrix[i][j]/(refs[i][1]*refs[j][1])**.5:.12g}")
    caps=p.get("capacitance_pf",{})
    if caps:
        if elem("Vguardprobe"):
            jack=guard_nodes[0] if guard_nodes else elem("Dguardcatch")[2];raw=elem("Vguardprobe")[1]
            pa=elem("Vqb1") or elem("Vqdrop");pa=pa[2]
            feed="f_feed"
        elif elem("Vqb1") and guard_nodes:
            jack,raw=guard_nodes[:2]
            feed,pa=elem("Vqb1")[1:3]
        elif elem("RB3"):
            jack=(elem("Llead") or ["","","jack"])[2]
            if jack=="raw":jack="j1"
            raw="raw";feed="feed";pa="pa"
        else:jack=raw=feed=pa=None
        if pa:
            nodemap={"J1_PLUS":jack,"VIN_RAW":raw,"VIN_FEED":feed,"FILTER_PA":pa,"VIN":"bus"}
            for i,(pair,pf) in enumerate(caps.items()):
                u,v=pair.split("--")
                if pf>0 and u in nodemap and v in nodemap:
                    lines.insert(1,f"Ccross{i} {nodemap[u]} {nodemap[v]} {pf:.12g}p")
    lines[0]="Group 15 Layout FW | "+lines[0].split("|")[-1].strip()
    lines.insert(1,"* FW board SHA256 "+p["board_sha256"]+"; retained bridge compares to the released E fixture.")
    ret="\n".join(lines)+"\n"
    if "Dbody1 " in deck:
        ret=ret.replace("let block1=v(raw)-v(common)","let block1=v(f_off_raw)-v(common)").replace("let block2=v(feed)-v(common)","let block2=v(f_off_feed)-v(common)")

    if "Bby raw feed" in deck or "Dbody1 " in deck or "Bcontact source jack" in deck:
        # Numerical shunts regularize the initially floating charge nodes.
        # 10 fF is <0.02% of the smallest 60 pF EMC branch.
        ret=ret.replace(".options ", ".options rshunt=1e12 cshunt=10f ")
    br=p.get("bridge_delta",{})
    dr=br.get("R_ohm",0);dl=br.get("L_H",0)
    if dr:
        deck=deck.replace("0.0763221259597",f"{.0763221259597+dr:.14g}")
    if dl:
        deck=re.sub(r"^(Lleak \S+ \S+) (\S+)",lambda m:m[1]+" "+f"{value(m[2])+dl:.14g}",deck,flags=re.M|re.I)
    if "Binput bus 0" in deck:
        ret=ret.replace("rshunt=1e12","rshunt=1e13")
        ret=ret.replace("0.915 0 18u","0.915 0 12u")

    if p.get("measure_windings", False):
        ret=winding_measurements(ret,p)
    return ret
