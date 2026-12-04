% Read the two held curves in the PLECS Bode window.
% Run after "Compare plant and fitted loop", or after loading Layout_F_Bode.trace.
% The most recently held trace is first in the PLECS cursor vectors.
scope = 'Layout_F_voltage_loop/Analyses/Voltage loop comparison';
labels = {'Fitted Type II loop', 'Uncompensated plant'};
limits = [500, 1500];
check = plecs('scope', scope, 'GetCursorData', limits);
assert(numel(check.cursorData{1}{1}.cursor1) == 2, 'Load the two saved traces first.');
records = zeros(2, 4);
for k = 1:2
    lo = limits(1);
    hi = limits(2);
    assert(check.cursorData{1}{1}.cursor1(k)>0 && check.cursorData{1}{1}.cursor2(k)<0);
    for iteration = 1:36
        f = sqrt(lo*hi);
        c = plecs('scope', scope, 'GetCursorData', [f f]);
        if c.cursorData{1}{1}.cursor1(k)>0
            lo = f;
        else
            hi = f;
        end
    end
    f = sqrt(lo*hi);
    c = plecs('scope', scope, 'GetCursorData', [f f]);
    gain = c.cursorData{1}{1}.cursor1(k);
    ph = c.cursorData{2}{1}.cursor1(k);
    pm = NaN;
    if k==1, pm=180+ph; end
    records(k,:) = [f gain ph pm];
    fprintf('%s   %.3f Hz   %.3f dB   %.3f degrees\n', labels{k}, f, gain, ph);
end
if exist('crossing_file','var')
    fid=fopen(crossing_file,'w');
    assert(fid>=0);
    fprintf(fid,'trace,frequency_Hz,native_cursor_gain_dB,native_cursor_phase_deg,phase_margin_deg\n');
    fprintf(fid,'%s,%.10f,%.12g,%.10f,%.10f\n',labels{1},records(1,:));
    fprintf(fid,'%s,%.10f,%.12g,%.10f,\n',labels{2},records(2,1:3));
    fclose(fid);
end
