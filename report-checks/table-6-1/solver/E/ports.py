PORTS = {
    'VIN':[('V1','C1.1','Q1.2'),('V3','C1.1','Q3.2'),('V5','C1.1','C5.1'),('V6','C1.1','C6.1')],
    'AGND':[('G1','RC13.2','C1.2'),('G5','RC13.2','C5.2'),('G6','RC13.2','C6.2')],
    'PGND_S':[('S2','DBLK2.2','RC13.1'),('S4','DBLK4.2','RC13.1')],
    'NODE_A':[('A1','DBLK1.2','T1.1'),('A2','T1.1','Q2.2')],
    'NODE_B':[('B3','DBLK3.2','T1.2'),('B4','T1.2','Q4.2')]
}
for i in range(1,5):
    old=['NODE_A','PGND_S','NODE_B','PGND_S'][i-1]
    drain=['VIN','NODE_A','VIN','NODE_B'][i-1]
    PORTS[f'SRC_Q{i}']=[(f'X{i}',f'Q{i}.3',f'DBLK{i}.A')]
    PORTS[old].append((f'U{i}',f'DBLK{i}.2',f'DFW{i}.A'))
    PORTS[drain].append((f'Y{i}',f'DFW{i}.3',f'Q{i}.2'))
    driver=1+(i-1)//2
    PORTS[old].append((f'H{i}',f'DBLK{i}.2',f'UG{driver}.'+('4' if i%2 else '7')))
    PORTS[f'DRV_Q{i}']=[(f'O{i}',f'UG{driver}.'+('3' if i%2 else '8'),f'RG{3*i-2}.1')]
    PORTS[f'GATE_Q{i}']=[(f'E{i}',f'RG{3*i-2}.2',f'Q{i}.1')]
