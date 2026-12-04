/* Physical timing model and the exact production state machine. Compile with any C99 host compiler. */
#include <stdio.h>
#include <string.h>
#include <math.h>
#include "interlock.c"
static int exercise(double line,double resistance,double cap,int mode) {
    struct supervisor s={0};
    double v=(mode==4?line-0.04:mode==6?60:0),peak=0,command_diff=0,close_time=-1,first_ready=-1;
    int ever_ready=0,ready_at_end=0,bad=0,detect=-1,old_command=0;
    double contact_age=0,vin=0;
    for (int us=0;us<2000000;us+=5) {
        int raw_on=(mode!=2 || us>=40000) && !(mode==4 && us>=260000 && us<270000);
        int aux_on=(mode!=3 || us>=40000) && !(mode==7 && us>=260000 && us<278000);
        vin=raw_on?line:0;
        if(!raw_on || !aux_on) {s=(struct supervisor){0}; contact_age=0;}
        if(s.relay)contact_age+=5;else contact_age=0;
        int contact=(mode==5) || ((contact_age>=6000) && mode!=1 && !(mode==8 && us>=260000));
        double path=contact?0.068:resistance;
        double demand=(s.load?v/1028.0:0)+0.00012 + (s.ready && mode!=8?1.55:0);
        /* Exponential solution avoids timestep error for the low-resistance bypass. Reverse FET blocks backfeed. */
        double ideal=vin-0.030,eq=ideal-path*demand,amps=0;
        if(ideal>v && raw_on) {
            amps=(ideal-v)/path;
            v=eq+(v-eq)*exp(-0.000005/(path*cap));
        } else v=fmax(0,v-demand*0.000005/cap);
        if(amps>peak)peak=amps;
        if(us%1000==0) {
            double diff=vin-v;
            int adc=(int)lround(fmin(0.52,fmax(-2.49,diff))*1024/5);
            step(&s,adc,aux_on?543:0,raw_on);
            if(s.relay && !old_command) {command_diff=fabs(diff);close_time=us/1000.;if(command_diff>0.1 || close_time<15)bad=1;}
            if(s.ready) {ever_ready=1;if(first_ready<0)first_ready=us/1000.;}
            if(mode==8 && us>=260000 && !s.ready && detect<0)detect=us/1000-260;
            old_command=s.relay;
        }
    }
    ready_at_end=s.ready;
    int charging_fault=(mode==1 || mode==5);
    int expected=(mode==6 && line<60)?!s.ready:(charging_fault?!ever_ready:mode==8?(ever_ready&&!s.ready&&detect>=0&&detect<=65):(ever_ready&&ready_at_end));
    int pass=expected&&!bad&&(mode==5 || peak<=(line==40?15:line==50?12:10));
    printf("%.0f,%.2f,%.1f,%d,%.4f,%.4f,%.1f,%.1f,%d,%d,%d\n",line,resistance,cap*1e6,mode,peak,command_diff,close_time,first_ready,detect,s.ready,pass);
    return !pass;
}
int main(void) {
    int bad=0;puts("line_V,Rpre_ohm,Cbus_uF,scenario,peak_J1_A_model,absolute_delta_at_command_V,last_close_command_ms,first_BUS_READY_ms,dropout_detect_ms,final_ready,pass");
    for(int line=40;line<=60;line+=10)for(int r=-1;r<=1;r+=2)for(int c=-1;c<=1;c+=2)for(int mode=0;mode<9;++mode)
        bad+=exercise(line,10*(1+r*.05),102e-6*(1+c*.20),mode);
    return bad?1:0;
}

