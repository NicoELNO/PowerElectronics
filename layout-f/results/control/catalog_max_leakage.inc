* TLV1811DBVR, LT1634AIS8-2.5 and BSS123LT1G. SGND only.
* Offset source represents the aggregate equivalent J2 threshold error used in this specimen.
Rovrefbias out fwovref 47k
Bovrefmin fwovref 0 I=8u*max(0,min(1,V(fwovref,0)/2.5))
Bovshunt fwovref 0 I=max(0,(V(fwovref,0)-2.5)/.5)
Covref fwovref 0 60p IC=0
Rovtopa out fwovdiv 38.3k
Rovtopb fwovdiv fwovplus 332
Rovbottom fwovplus 0 10k
Rovhyst fwovout fwovplus 9.09Meg
Bovcmd fwovdrv 0 V=max(0,V(out,0))*min(1,max(0,(V(out,0)-2.4)/.3))*(.5+.5*tanh((V(fwovplus,fwovref)-(0/4.86745))/.0005))
Rovsend fwovdrv fwovtx 1k
Tovdelay fwovtx 0 fwovrx 0 Z0=1k TD=4.65e-07
Rovterm fwovrx 0 1k
Bovbuf fwovbuf 0 V=2*V(fwovrx,0)
Rovdrv fwovbuf fwovout 60
Rovgate fwovout fwovgate 1k
Rovoff fwovgate 0 100k
Covgs fwovgate 0 16p
Covgd fwovgate fwovdrain 4p IC=0
Covds fwovdrain 0 6p IC=0
* Level-1 channel adjusted to the 10 V Rds(on) envelope, including the 25 C max 6 ohm.
Movsink fwovdrain fwovgate 0 0 FWOVMOS W=1u L=1u
.model FWOVMOS NMOS(Level=1 Vto=2.8 Kp=0.023148148148148 Lambda=0 Is=1p)
Rovlimit fbk fwovdrain 47
Bovquiescent out 0 I=8.5u*min(1,max(0,V(out,0)/2.7))
Bovoutputrail out 0 I=max(0,V(fwovbuf,fwovout)/60)
* TLV1812 channel B, reference on fwuvref, P-channel BSS84.
Ruvref accref fwuvref 100000
Cuvref fwuvref 0 2.2e-06 IC=0
Ruvins fwuvref 0 227000000
Iuvbias fwuvref 0 0
Ruvtopa out fwuvdiv 37.4k
Ruvtopb fwuvdiv fwuvplus 226
Ruvbottom fwuvplus 0 10k
Ruvhyst fwuvout fwuvplus 7.50Meg
Buvcmd fwuvdrv 0 V=max(0,V(out,0))*min(1,max(0,(V(out,0)-2.4)/.3))*(.5+.5*tanh((V(fwuvplus,fwuvref)-(0/4.76762))/.0005))
Ruvsend fwuvdrv fwuvtx 1k
Tuvdelay fwuvtx 0 fwuvrx 0 Z0=1k TD=4.65e-07
Ruvterm fwuvrx 0 1k
Buvbuf fwuvbuf 0 V=2*V(fwuvrx,0)
Ruvdrv fwuvbuf fwuvout 60
Ruvgate fwuvout fwuvgate 1k
Ruvoff fwuvgate leda 100k
Cuvgs fwuvgate leda 68p IC=0
Cuvgd fwuvgate fwuvdrain 5p IC=0
Cuvds fwuvdrain leda 5p IC=0
Muvsink fwuvdrain fwuvgate leda leda FWUVMOS W=1u L=1u
.model FWUVMOS PMOS(Level=1 Vto=-2 Kp=0.033333333333333 Lambda=0 Is=1p)
Ruvlimit fwuvdrain fbk 10
Buvquiescent out 0 I=8.5u*min(1,max(0,V(out,0)/2.7))
Buvoutputrail out 0 I=max(0,V(fwuvbuf,fwuvout)/60)
Vaux_precision accref 0 2.5035966

* Extra worst-case off-state capacitance and leakage (both auxiliary FETs).
Cextra_ov fwovdrain 0 75p
Rextra_ov fwovdrain 0 83333
Cextra_uv fwuvdrain leda 75p
Rextra_uv fwuvdrain leda 83333

* Hot TAJ bound at rated voltage. Current supplied through the first physical VCOMMAND shelf.
Icf3_hot shelf_1 0 18.75u
