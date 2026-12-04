/* Group 15 input path sequencer. ATtiny84A, internal 8 MHz RC / 8.
 * Inputs in ADC counts referred to VCC. The difference amplifier has unity gain.
 * One tick per millisecond. Reset, watchdog or missing supplies drop all outputs.
 */
#include <stdint.h>
#include <stdlib.h>
enum phase { QUALIFY, OPEN_PROOF, RECOVER, OPERATE, CLOSED_PROOF, RUN, WITNESS, LOCKOUT };
struct supervisor { enum phase state; uint16_t ticks; int16_t unloaded; uint8_t relay, load, ready; };
static void enter(struct supervisor *s, enum phase next) { s->state=next; s->ticks=0; }
static void step(struct supervisor *s, int16_t diff, uint16_t aux, uint8_t raw_ok) {
    if (!raw_ok || aux < 480 || aux > 610) {
        *s=(struct supervisor){0};
        return;
    }
    ++s->ticks;
    switch(s->state) {
    case QUALIFY:
        if (abs(diff)>12) s->ticks=0;
        if (s->ticks>=24) enter(s,OPEN_PROOF);
        break;
    case OPEN_PROOF:
        if (s->ticks>=10) enter(s,(diff>=47 && diff<=170)?RECOVER:LOCKOUT);
        break;
    case RECOVER:
        if (abs(diff)>12) s->ticks=0;
        if (s->ticks>=10) enter(s,OPERATE);
        break;
    case OPERATE:
        if (s->ticks>=12) enter(s,CLOSED_PROOF);
        break;
    case CLOSED_PROOF:
        if (s->ticks>=10) enter(s,abs(diff)<=14?RUN:LOCKOUT);
        break;
    case RUN:
        if (diff>60 || diff< -24) enter(s,LOCKOUT);
        else if (s->ticks>=48) { s->unloaded=diff; enter(s,WITNESS); }
        break;
    case WITNESS:
        if (diff>60 || diff< -24) enter(s,LOCKOUT);
        else if (s->ticks>=8) enter(s,abs(diff-s->unloaded)<=40?RUN:LOCKOUT);
        break;
    case LOCKOUT:
        break; /* Input removal or auxiliary cycling re-arms through reset. */
    }
    s->relay=(s->state==OPERATE || s->state==CLOSED_PROOF || s->state==RUN || s->state==WITNESS);
    s->load=(s->state==OPEN_PROOF || s->state==CLOSED_PROOF || s->state==WITNESS);
    s->ready=(s->state==RUN || s->state==WITNESS);
}
#ifdef __AVR__
#include <avr/io.h>
#include <avr/wdt.h>
#include <avr/interrupt.h>
static uint16_t sample(uint8_t channel) {
    ADMUX=channel; /* REFS1:0=00 uses VCC on this device. Single-ended. */
    ADCSRA|=_BV(ADSC);
    while (ADCSRA&_BV(ADSC)) {}
    ADCSRA|=_BV(ADSC); /* Discard first conversion after changing the multiplexer. */
    while (ADCSRA&_BV(ADSC)) {}
    return ADC;
}
int main(void) {
    struct supervisor unit={0};
    MCUSR=0;
    wdt_disable();
    PORTB=0;
    DDRB=_BV(PB0)|_BV(PB1)|_BV(PB2);
    ADCSRA=_BV(ADEN)|_BV(ADPS1)|_BV(ADPS0); /* 125 kHz ADC. */
    TCCR0A=_BV(WGM01); OCR0A=124; TCCR0B=_BV(CS01);
    wdt_enable(WDTO_30MS);
    for (;;) {
        while (!(TIFR0&_BV(OCF0A))) {}
        TIFR0=_BV(OCF0A);
        uint16_t baseline=sample(3);
        int16_t diff=(int16_t)sample(7)-(int16_t)baseline;
        uint16_t aux=sample(2);
        if (baseline<465 || baseline>558) { unit=(struct supervisor){0}; }
        else { step(&unit,diff,aux,1); }
        PORTB=(unit.relay?_BV(PB0):0)|(unit.load?_BV(PB1):0)|(unit.ready?_BV(PB2):0);
        wdt_reset();
    }
}
#else
void simulate_tick(struct supervisor *s,int16_t d,uint16_t a,uint8_t raw){step(s,d,a,raw);}
#endif

