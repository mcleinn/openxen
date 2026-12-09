// Starts one SuperCollider patch on a chosen output device, without changing the patch:
//
//     sclang host/synth/sc_start.scd <patch.scd> <name>
//
// Windows' default output can change after a restart (for example to a monitor's HDMI audio),
// and a patch that boots with the default then plays where nobody hears it. This file sets the
// device as the default of every sound server created afterwards (and of the default server),
// then runs the patch. The device is the first output whose name contains OPENXEN_SC_OUT
// (default "LG", the monitor that also plays Windows' sound), MME preferred; set OPENXEN_SC_OUT
// to an empty string for Windows' default.
// The chosen device is written to build/run/sc-<name>.txt for host/tools/play_status.ps1.
//
// It also answers /openxen/chime <Hz> on every port of this sclang (the patch's command port
// included) with a short bell on the patch's running server: proof that this program sounds.

var patch = thisProcess.argv[0];
var name = thisProcess.argv[1] ? "sc";
var here = PathName(thisProcess.nowExecutingPath).pathOnly;
var runDir = (here +/+ "../../build/run").standardizePath;
var want = "OPENXEN_SC_OUT".getenv ? "LG";
var out, in, api, file;

if(thisProcess.platform.name == \windows and: { want.size > 0 }) {
    var outs = ServerOptions.outDevices, ins = ServerOptions.inDevices;
    ["MME", "Windows WASAPI", "Windows DirectSound"].do { |a|
        if(out.isNil) {
            out = outs.detect { |d| d.beginsWith(a) and: { d.containsi(want) } };
            if(out.notNil) { api = a };
        };
    };
    if(out.notNil) {
        // the input must use the same driver type as the output; the patches use no input
        in = ins.detect { |d| d.beginsWith(api) and: { d.containsi("Sound Mapper") or: { d.containsi("Primary") } } }
            ?? { ins.detect { |d| d.beginsWith(api) } };
        ServerOptions.defaultValues[\outDevice] = out;
        ServerOptions.defaultValues[\inDevice] = in;
        Server.all.do { |srv| srv.options.outDevice = out; srv.options.inDevice = in };
        "% output: %".format(name, out).postln;
    } {
        "\n*** % WARNING: no output device containing \"%\"; using Windows' default output.\n*** Devices: %\n"
            .format(name, want, outs).postln;
    };
};
File.mkdir(runDir);
file = File(runDir +/+ "sc-%.txt".format(name), "w");
if(file.isOpen) { file.write(out ? "Windows default"); file.close };

OSCdef(\openxenChime, { |msg|
    var srv = Server.all.detect { |x| x.serverRunning };
    var freq = (msg[1] ? 880).asFloat;
    if(srv.notNil) {
        fork {
            if(~openxenChimeServer != srv) {
                SynthDef(\openxenChime, { |freq = 880, amp = 0.2|
                    var env = EnvGen.kr(Env.perc(0.005, 1.8), doneAction: 2);
                    var sig = SinOsc.ar(freq) + (0.3 * SinOsc.ar(freq * 2.76)) + (0.12 * SinOsc.ar(freq * 5.4));
                    Out.ar(0, (sig * env * amp) ! 2);
                }).send(srv);
                srv.sync;
                ~openxenChimeServer = srv;
            };
            Synth(\openxenChime, [\freq, freq], srv);
            "% chime %".format(name, freq.round(1)).postln;
        };
    };
}, '/openxen/chime');

// Output meter: what this program actually sends to the speakers, for host/tutor's trace
// tool. One small synth after everything the patch plays (a group after the default group)
// measures the output 20 times a second: level (fast envelope), loudness (slow RMS) and
// brightness (spectral centroid, Hz). sclang keeps the last minute; nothing is sent anywhere
// unless asked: /openxen/levels <seconds> on any port of this sclang is answered to the sender
// with /openxen/levels.reply <now> <chunk> <chunks> then [age_s, level, rms, centroid] * n,
// in chunks of 150 (an OSC message must stay small). Cost: one FFT of 1024 points per
// 23 ms on the server, a few array writes a second here.
~openxenLevels = Array.newClear(1200);     // 60 s at 20 per second: [time, level, rms, centroid]
~openxenLevelPos = 0;
OSCdef(\openxenLevel, { |msg|
    ~openxenLevels[~openxenLevelPos] = [Main.elapsedTime, msg[3], msg[4], msg[5]];
    ~openxenLevelPos = (~openxenLevelPos + 1) % ~openxenLevels.size;
}, '/openxen/level');
OSCdef(\openxenLevelsQuery, { |msg, time, addr|
    var now = Main.elapsedTime, secs = (msg[1] ? 10).asFloat.clip(0.1, 60), rows, chunks;
    rows = ~openxenLevels.rotate(~openxenLevelPos.neg)      // oldest first
        .select { |r| r.notNil and: { r[0] >= (now - secs) } }
        .collect { |r| [now - r[0], r[1], r[2], r[3]] };
    chunks = rows.clump(150);
    if(chunks.isEmpty) { chunks = [[]] };
    chunks.do { |c, i| addr.sendMsg('/openxen/levels.reply', now, i, chunks.size, *c.flatten) };
}, '/openxen/levels');
// Silent preview (host/tutor/preview.py): /openxen/mute <seconds> keeps the output away from the
// speakers for at most that long (0 = sound again now) while the meter goes on measuring what
// would have sounded. Answered with /openxen/mute.reply <1 if the meter is there, else 0>. The mute
// always ends by itself, so a tutor that dies mid-preview cannot leave the piano silent.
// Balance: /openxen/balance <-1..1> on any port of this sclang (-1 left only, 0 centre, 1 right
// only). Only the weaker side is turned down, nothing is boosted. Kept in build/run/balance.txt
// (one number, read at start; written by host/tools/balance.py), answered with
// /openxen/balance.reply <balance>. The meter measures before it.
~openxenBalance = if(File.exists(runDir +/+ "balance.txt")) {
    File.readAllString(runDir +/+ "balance.txt").asFloat.clip(-1, 1)
} { 0 };
OSCdef(\openxenBalance, { |msg, time, addr|
    ~openxenBalance = (msg[1] ? 0).asFloat.clip(-1, 1);
    ~openxenMeterSynth !? { |m| m.set(\balance, ~openxenBalance) };
    "% balance %".format(name, ~openxenBalance.round(0.01)).postln;
    addr.sendMsg('/openxen/balance.reply', ~openxenBalance);
}, '/openxen/balance');
// Output gain: /openxen/gain <0..1> on any port of this sclang, smoothed over 0.3 s, answered
// with /openxen/gain.reply <gain>. The tutor turns its drone down with it while a demo plays,
// so the demo is heard (2026-12-09: the drone covered it); back to 1 afterwards. Not kept: a
// restarted program starts at 1. The meter measures before it.
~openxenGain = 1;
OSCdef(\openxenGain, { |msg, time, addr|
    ~openxenGain = (msg[1] ? 1).asFloat.clip(0, 1);
    ~openxenMeterSynth !? { |m| m.set(\gain, ~openxenGain) };
    addr.sendMsg('/openxen/gain.reply', ~openxenGain);
}, '/openxen/gain');
~openxenMuteGen = 0;
OSCdef(\openxenMute, { |msg, time, addr|
    var secs = (msg[1] ? 0).asFloat.clip(0, 120), gen;
    ~openxenMuteGen = ~openxenMuteGen + 1;
    gen = ~openxenMuteGen;
    ~openxenMeterSynth !? { |m| m.set(\mute, (secs > 0).asInteger) };
    if(secs > 0) {
        SystemClock.sched(secs, {
            if(~openxenMuteGen == gen) { ~openxenMeterSynth !? { |m| m.set(\mute, 0) } };
            nil
        });
    };
    addr.sendMsg('/openxen/mute.reply', ~openxenMeterSynth.notNil.asInteger);
}, '/openxen/mute');
// Server watchdog (Linux, where systemd runs this file): when the patch's sound server dies and
// stays gone for 15 s, sclang quits with exit code 1, so that the service's Restart=on-failure
// starts the whole patch again. Without it, a JACK restart (it kills every sound server) left the
// piano receiving every key but silent until restarted by hand (2026-12-04). On Windows the patch
// runs in a window of play.ps1, which stays as it was.
~openxenWatchdog = thisProcess.platform.name == \linux;
fork {
    var meterServer, meterPid, lostSince;
    SynthDef(\openxenMeter, { |rate = 20, mute = 0, balance = 0, gain = 1|
        var in = In.ar(0, 2);
        var sig = Mix(in) * 0.5;
        var trig = Impulse.kr(rate);
        // the highest sample of each report interval, held until the next report: Amplitude.kr
        // looked once per control block and missed a note's peak by ~15 dB, an envelope follower
        // still decayed ~4 dB between reports (2026-11-30, both compared with a recording)
        var trigA = Impulse.ar(rate);
        var level = A2K.kr(Latch.ar(Peak.ar(sig.abs, Delay1.ar(trigA)), trigA));
        var rms = A2K.kr(LPF.ar(sig.squared, 8).max(0).sqrt);
        var centroid = SpecCentroid.kr(FFT(LocalBuf(1024), sig));
        SendReply.kr(trig, '/openxen/level', [level, rms, centroid]);
        // measured above; balanced and silenced here
        balance = balance.lag(0.05);
        ReplaceOut.ar(0, in * (1 - mute.lag(0.02)) * gain.lag(0.3) * [(1 - balance).min(1), (1 + balance).min(1)]);
    }).add;
    loop {
        var srv = Server.all.detect { |x| x.serverRunning };
        if(srv.notNil and: { srv != meterServer or: { srv.pid != meterPid } }) {
            1.wait;                           // let the patch make its own groups and synths first
            if(srv.serverRunning) {
                SynthDescLib.global[\openxenMeter].def.send(srv);
                srv.sync;
                ~openxenMeterSynth = Synth(\openxenMeter, [\balance, ~openxenBalance, \gain, ~openxenGain], target: Group.after(srv.defaultGroup));
                meterServer = srv; meterPid = srv.pid;
                "% output meter on".format(name).postln;
            };
        };
        if(~openxenWatchdog and: { meterServer.notNil }) {
            if(srv.isNil) {
                lostSince = lostSince ? Main.elapsedTime;
                if(Main.elapsedTime - lostSince >= 15) {
                    "% sound server gone for 15 s, quitting so that it is started again".format(name).postln;
                    1.exit;
                };
            } {
                lostSince = nil;
            };
        };
        1.wait;
    };
};

thisProcess.interpreter.executeFile(patch);
