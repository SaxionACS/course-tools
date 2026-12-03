// The superloop interpreter against gcc, run by scripts/check.py:
//
//     quarto run tests/superloop_gcc.js [BLOCKS.json]
//
// 1. Random integer expressions over every type the widget knows, with edge
//    values, each run by the interpreter (undefined_behavior: stop) and by a
//    program gcc compiles with UndefinedBehaviorSanitizer, and clang too (a
//    second UBSan: gcc folds some undefined behaviour away, see againstGcc).
//    Where the interpreter gives a value, gcc must give the same one and
//    neither UBSan may find anything; where the interpreter stops with
//    undefined behaviour, gcc's UBSan or clang's must report it. Where clang
//    is missing (not in CI), what only clang could confirm is listed, not
//    failed. gcc and clang run with -m32 -funsigned-char where they can
//    (gcc-multilib: int and long 32 bits, char unsigned, as on the RP2040);
//    without -m32 (64-bit long), the expressions leave long out.
// 2. BLOCKS.json (written by check.py): [{where, config}], superloop blocks;
//    the program of every variant must compile with gcc (toC: a fragment's
//    statements in main()) against a pico/stdlib.h made from the interpreter's
//    own list of SDK functions. Blocks with a mistake (the build reports it)
//    are left out.
// 3. printf against the Pico SDK's own printf.c (pico_printf): random formats
//    and values, formatted by the widget and by printf.c compiled with gcc
//    (vfctprintf, as the SDK's printf calls it). printf.c comes from
//    PICO_SDK_PATH, or is downloaded from the SDK at the tag PICO_SDK below.
// 4. The parser. 1 puts parentheses around every operation, so it checks the
//    arithmetic; here C is written as people write it: operators meet without
//    parentheses (a - b * c << d, a ? b : c ? d : e), unary operators and
//    casts stand in front of operands (-a++, (uint)-b * 2, (uint8_t)~c), with
//    the SDK's typedef names, literals of every form, the comma operator.
//    a. Expressions: their values, as in 1.
//    b. Statements that change variables (a = b += c, -a++, (int8_t)b--):
//       the values of all variables afterwards, as in 1. Each variable changes
//       at most once and is not read otherwise, so no statement has undefined
//       behaviour that UBSan cannot see.
//    c. Statements that C rejects or accepts: assignments to what is no
//       variable (a || b = 1, (uint8_t)a = 3, c ? a : b = 3, a++ = 1), and
//       the statements of b with one token left out, doubled, swapped with the
//       next or put in. The widget must reject exactly what gcc
//       (-std=c2x -pedantic-errors) rejects, except what it leaves out on
//       purpose (pointers, arrays, ...: "not supported in this widget").
//
// SUPERLOOP_CASES (default 4000) and SUPERLOOP_SEED change the random cases;
// CC the compiler (default gcc), CLANG the second one (default clang).
const PICO_SDK = '2.3.1';   // the SDK whose printf the widget copies (docs/superloop.md); move it forward here
const here = new URL('.', import.meta.url);
(0, eval)(await Deno.readTextFile(new URL('../src/course_tools/assets/superloop/superloop.js', here)));
const {compile, readConfig, Machine, internals: I} = globalThis.CourseSuperloop;

let passed = 0;
const failed = [];
function ok(condition, what, detail = '') {
  if (condition) passed++;
  else failed.push(`${what}${detail !== '' ? `: ${detail}` : ''}`);
}
const CC = Deno.env.get('CC') || 'gcc';
const tmp = await Deno.makeTempDir({prefix: 'superloop-gcc-'});
async function sh(cmd, args) {
  const out = await new Deno.Command(cmd, {args, stdout: 'piped', stderr: 'piped'}).output();
  const dec = new TextDecoder();
  return {code: out.code, stdout: dec.decode(out.stdout), stderr: dec.decode(out.stderr)};
}

// --- the compiler: -m32 where the 32-bit C library is there ---------------------------
await Deno.writeTextFile(`${tmp}/probe.c`, '#include <stdint.h>\n#include <stdio.h>\nint main(void) { return sizeof(long) == 4 ? 0 : 1; }\n');
const m32 = (await sh(CC, ['-m32', '-o', `${tmp}/probe`, `${tmp}/probe.c`])).code === 0 && (await sh(`${tmp}/probe`, [])).code === 0;
const ARCH = m32 ? ['-m32'] : [];
// in CI (gcc-multilib installed), the 64-bit way out is a failure: long must be tested too
if (Deno.env.get('SUPERLOOP_REQUIRE_M32')) ok(m32, 'gcc -m32 works (gcc-multilib)');
// clang (CLANG, default clang): a second UBSan, where gcc's front end folds undefined behaviour away (see againstGcc)
const CLANG = Deno.env.get('CLANG') || 'clang';
const CLANG_VERSION = await sh(CLANG, ['-dumpversion']).then(r => (r.code === 0 ? r.stdout.trim() : null), () => null);
if (Deno.env.get('CI')) ok(CLANG_VERSION, `clang is installed (${CLANG})`);
console.log(`gcc: ${(await sh(CC, ['-dumpfullversion'])).stdout.trim()}, ${m32 ? '-m32 (long is 32 bits, as on the RP2040)' : '64-bit (gcc-multilib is missing: long is left out)'}; clang: ${CLANG_VERSION || 'not installed'}`);

// --- the stand-in for pico/stdlib.h: the interpreter's SDK functions and constants ---------
// (printf, puts, putchar and getchar come from the C library's stdio.h, as on the Pico)
const cType = t => (t === 'str' ? 'const char *' : t);
const stub = ['#ifndef SUPERLOOP_STUB_H', '#define SUPERLOOP_STUB_H', '#include <stdint.h>', '#include <stdbool.h>', '#include <limits.h>',
  '#include <stdio.h>', '#include <inttypes.h>',
  'typedef unsigned int uint;', 'typedef uint64_t absolute_time_t;', 'enum gpio_dir { GPIO_OUT = 1, GPIO_IN = 0 };',
  'enum pico_error_codes { PICO_OK = 0, PICO_ERROR_NONE = 0, PICO_ERROR_GENERIC = -1, PICO_ERROR_TIMEOUT = -2, PICO_ERROR_NO_DATA = -3 };',
  'extern const absolute_time_t nil_time;', 'extern const absolute_time_t at_the_end_of_time;',
  ...Object.entries(I.SDK).filter(([, f]) => !f.libc).map(([name, f]) => `${cType(f.ret)} ${name}(${f.params.length ? f.params.map(cType).join(', ') : 'void'});`), '#endif', ''].join('\n');
for (const h of ['pico/stdlib.h', 'pico/time.h', 'hardware/gpio.h', 'hardware/timer.h']) {
  await Deno.mkdir(`${tmp}/inc/${h.split('/')[0]}`, {recursive: true});
  await Deno.writeTextFile(`${tmp}/inc/${h}`, stub);
}
const consts = Object.keys(I.CONSTS).filter(k => !['true', 'false', 'GPIO_OUT', 'GPIO_IN', 'nil_time', 'at_the_end_of_time'].includes(k));
ok(consts.every(k => /^U?INT(8|16|32|64)?_(MAX|MIN)$|^PICO_(OK|ERROR_[A-Z_]+)$|^EOF$/.test(k)), 'the interpreter\'s constants are those of limits.h, stdint.h, stdio.h and pico/error.h', consts.join(' '));

// --- 1. random expressions ------------------------------------------------------------
const SEED = Number(Deno.env.get('SUPERLOOP_SEED') || 20261101);
// random numbers in [0, 1) from a seed (mulberry32: exact 32-bit arithmetic, so the stream does not repeat
// for 2^32 numbers; an LCG in floating point lost bits and repeated after about 10 000); 1 and 3 share
// one stream, 4 has its own
const stream = s => () => {
  s = (s + 0x6D2B79F5) | 0;
  let t = Math.imul(s ^ (s >>> 15), 1 | s);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};
const rnd = stream(SEED);
const pick = (list, r = rnd) => list[Math.floor(r() * list.length)];
const TYPES = [['bool', 1, false], ['char', 8, false], ['signed char', 8, true], ['unsigned char', 8, false], ['short', 16, true],
  ['unsigned short', 16, false], ['int', 32, true], ['unsigned', 32, false], ['long long', 64, true], ['unsigned long long', 64, false],
  ['int8_t', 8, true], ['uint8_t', 8, false], ['int16_t', 16, true], ['uint16_t', 16, false], ['int32_t', 32, true], ['uint32_t', 32, false],
  ['int64_t', 64, true], ['uint64_t', 64, false], ...(m32 ? [['long', 32, true], ['unsigned long', 32, false]] : [])];
const literal = (v, bits, signed) => {
  // the minimum of a signed type cannot be written as a literal: -9223372036854775807 - 1
  if (signed && v === -(1n << BigInt(bits - 1)) && bits >= 32) return `(-${(1n << BigInt(bits - 1)) - 1n}${bits === 64 ? 'LL' : ''} - 1)`;
  return `${v}${bits === 64 ? (signed ? 'LL' : 'ULL') : !signed && bits === 32 ? 'u' : ''}`;
};
function value([, bits, signed], random = rnd) {
  if (bits === 1) return random() < 0.5 ? 1n : 0n;
  const lo = signed ? -(1n << BigInt(bits - 1)) : 0n, hi = signed ? (1n << BigInt(bits - 1)) - 1n : (1n << BigInt(bits)) - 1n;
  const edges = [lo, hi, 0n, 1n, hi - 1n, ...(signed ? [-1n, lo + 1n] : []), 2n, BigInt(bits), BigInt(bits - 1)];
  const r = random();
  if (r < 0.45) return pick(edges.filter(x => x >= lo && x <= hi), random);
  if (r < 0.75) { const x = BigInt(Math.floor(random() * 201) - 100); return x < lo ? lo : x > hi ? hi : x; }
  const span = hi - lo + 1n;
  return lo + BigInt(Math.floor(random() * 2 ** 30)) * span / (1n << 30n);
}
// variables of random types and values, and their declarations (volatile: gcc computes at run time, so UBSan sees it)
function variables(n, random = rnd) {
  const vars = Array.from({length: n}, (_, i) => { const t = pick(TYPES, random); return {name: `v${i}`, t, v: value(t, random)}; });
  return {vars, decls: vars.map(x => `volatile ${x.t[0]} ${x.name} = ${literal(x.v, x.t[1], x.t[2])};`).join(' ')};
}

// Cases {decls, stmt, outs}: the declarations and the statement, run by the interpreter (undefined_behavior:
// stop) and by a program gcc compiles with UndefinedBehaviorSanitizer; both give the values of the
// expressions `outs` (as unsigned long long). In gcc's program the statement has a line of its own, so a
// report of UBSan names its case. UBSan reports a division by zero (or INT_MIN / -1) and then lets it
// run: x86 traps (SIGFPE), so the program jumps to the next case.
// gcc's front end folds some operations away before UBSan sees them, even at -O0: constant expressions
// ('\377' + INT_MAX), values nobody uses (the left of a comma), a - b || c (a != b || c), x * 0, and
// arithmetic whose result is cut to a smaller type ((uint32_t)(a + b), int8_t -= long long). So the same
// program also runs compiled by clang, whose UBSan (in trap mode: no run-time library, also with -m32)
// sees all of them. Where the interpreter stops with undefined behaviour, gcc's UBSan or clang's must
// find it; where it gives a value, gcc must give the same and neither UBSan may find anything.
// Sets c.error (the interpreter cannot compile it); returns {build, clang, values, both, bad, unconfirmed}.
async function againstGcc(cases, name) {
  for (const c of cases) {
    const rs = c.outs.map((_, i) => `r${i}`);
    try {
      const m = new Machine(compile(`uint64_t ${rs.join(', ')};\nint main(void) {\n  ${c.decls}\n  ${c.stmt}\n  ${c.outs.map((o, i) => `${rs[i]} = (uint64_t)(${o});`).join(' ')}\n  return 0;\n}`), {ub: 'stop'});
      m.run(1e9, 1e5);
      if (m.returned) c.ours = rs.map((_, i) => String(m.globals[i])).join(' ');
      else c.ub = m.stopped ? m.stopped.message : 'did not finish';
    } catch (e) { c.error = e.message; }
  }
  const lines = ['#include <stdio.h>', '#include <stdint.h>', '#include <stdbool.h>', '#include <stddef.h>', '#include <limits.h>', '#include <signal.h>',
    '#include <setjmp.h>', 'typedef unsigned int uint;', 'typedef uint64_t absolute_time_t;',
    'static sigjmp_buf next;', 'static void trap(int s) { (void)s; siglongjmp(next, 1); }'];
  const lineOf = new Map();
  cases.forEach((c, k) => {
    lines.push(`static void t${k}(void) { ${c.decls}`);
    lines.push(`  ${c.stmt}`);
    lineOf.set(lines.length, k);
    lines.push(`  printf("${k}${' %llu'.repeat(c.outs.length)}\\n"${c.outs.map(o => `, (unsigned long long)(${o})`).join('')}); }`);
  });
  // SIGILL: clang's UBSan in trap mode
  lines.push('int main(void) {', '  setvbuf(stdout, NULL, _IONBF, 0);', '  signal(SIGFPE, trap);', '  signal(SIGILL, trap);',
    ...cases.map((_, k) => `  if (!sigsetjmp(next, 1)) t${k}(); else printf("${k} trap\\n");`), '  return 0;', '}', '');
  await Deno.writeTextFile(`${tmp}/${name}.c`, lines.join('\n'));
  // the output: case -> its values, or 'a trap'
  const results = stdout => new Map(stdout.trim().split('\n').filter(Boolean).map(l => { const [k, ...v] = l.split(' '); return [Number(k), v[0] === 'trap' ? 'a trap' : v.join(' ')]; }));
  const options = [...ARCH, '-funsigned-char', '-std=gnu11', '-O0', '-w', '-fsanitize=undefined', '-fno-sanitize=alignment'];
  const build = await sh(CC, [...options, '-o', `${tmp}/${name}`, `${tmp}/${name}.c`]);
  if (build.code !== 0) return {build};
  const out = await sh(`${tmp}/${name}`, []);
  const theirs = results(out.stdout);
  const flagged = new Map();
  for (const l of out.stderr.split('\n')) {
    const m = new RegExp(`${name}\\.c:(\\d+):\\d+: runtime error: (.*)`).exec(l);
    if (m && lineOf.has(Number(m[1]))) flagged.set(lineOf.get(Number(m[1])), m[2]);
  }
  // clang: a trap is undefined behaviour (SIGILL), or a division by zero (SIGFPE), which is too
  let clang = null, trapped = new Set();
  if (CLANG_VERSION) {
    clang = await sh(CLANG, [...options, '-fsanitize-trap=undefined', '-o', `${tmp}/${name}-clang`, `${tmp}/${name}.c`]);
    if (clang.code === 0) trapped = new Set([...results((await sh(`${tmp}/${name}-clang`, [])).stdout)].filter(([, v]) => v === 'a trap').map(([k]) => k));
  }
  let values = 0, both = 0;
  const bad = [], unconfirmed = [];
  cases.forEach((c, k) => {
    if (c.error) return;
    const what = `${c.decls} ${c.stmt}`;
    if (c.ub !== undefined) {
      if (flagged.has(k) || trapped.has(k)) both++;
      else if (!CLANG_VERSION) unconfirmed.push(`case ${k}: the interpreter stops ("${c.ub}"), gcc's UBSan finds nothing: ${what}`);
      else bad.push(`case ${k}: the interpreter stops ("${c.ub}"), neither UBSan finds anything (gcc gives ${theirs.get(k)}): ${what}`);
    } else if (flagged.has(k)) bad.push(`case ${k}: gcc's UBSan finds "${flagged.get(k)}", the interpreter gives ${c.ours}: ${what}`);
    else if (trapped.has(k)) bad.push(`case ${k}: clang's UBSan finds undefined behaviour, the interpreter gives ${c.ours}: ${what}`);
    else if (theirs.get(k) !== c.ours) bad.push(`case ${k}: gcc gives ${theirs.get(k)}, the interpreter ${c.ours}: ${what}`);
    else values++;
  });
  return {build, clang, values, both, bad, unconfirmed};
}
// the checks every use of againstGcc makes
function checkAgainstGcc(r, cases, what) {
  const e = cases.find(c => c.error);
  ok(!e, `the interpreter compiles all ${what}`, e && `${e.error}: ${e.decls} ${e.stmt}`);
  ok(r.build.code === 0, `gcc compiles the ${what}`, r.build.stderr.split('\n').slice(0, 5).join(' '));
  if (r.clang) ok(r.clang.code === 0, `clang compiles the ${what}`, r.clang.stderr.split('\n').slice(0, 5).join(' '));
  if (!r.bad) return;
  ok(r.bad.length === 0, `the interpreter agrees with gcc and the two UBSans on ${cases.length} ${what}`, `${r.bad.length} disagree:\n  ${r.bad.slice(0, 8).join('\n  ')}`);
  if (r.unconfirmed.length) console.log(`${what}: ${r.unconfirmed.length} undefined behaviour that gcc's UBSan cannot see and clang (not installed) would confirm:\n  ${r.unconfirmed.slice(0, 3).join('\n  ')}`);
}
const BIN = ['+', '-', '*', '/', '%', '<<', '>>', '&', '|', '^', '==', '!=', '<', '>', '<=', '>=', '&&', '||'];
function expression(vars, depth) {
  const r = rnd();
  if (depth === 0 || r < 0.25) return pick(vars).name;
  if (r < 0.37) return `${pick(['-', '~', '!', '+'])}(${expression(vars, depth - 1)})`;
  if (r < 0.45) return `(${pick(TYPES)[0]})(${expression(vars, depth - 1)})`;
  if (r < 0.5) return `(${expression(vars, depth - 1)} ? ${expression(vars, depth - 1)} : ${expression(vars, depth - 1)})`;
  return `(${expression(vars, depth - 1)} ${pick(BIN)} ${expression(vars, depth - 1)})`;
}
const N = Number(Deno.env.get('SUPERLOOP_CASES') || 4000);
{
  const cases = [];
  for (let k = 0; k < N; k++) {
    const {vars, decls} = variables(2 + Math.floor(rnd() * 3));
    cases.push({decls, stmt: `unsigned long long r = (unsigned long long)(${expression(vars, 1 + Math.floor(rnd() * 3))});`, outs: ['r']});
  }
  const r = await againstGcc(cases, 'cases');
  checkAgainstGcc(r, cases, 'random expressions');
  if (r.bad) {
    console.log(`random cases: ${N} (seed ${SEED}): ${r.values} values as gcc's, ${r.both} undefined behaviour found by the interpreter and UBSan`);
    ok(r.both > N / 50 && r.values > N / 2, 'the random cases cover values and undefined behaviour', `${r.values} values, ${r.both} undefined behaviour`);
  }
}

// --- 2. the programs of superloop blocks --------------------------------------------------
if (Deno.args[0]) {
  const blocks = [];
  for (const {where, config} of JSON.parse(await Deno.readTextFile(Deno.args[0]))) {
    let c;
    try { c = readConfig(config); } catch { continue; }
    const devices = c.devices.filter(d => !/^GP\d+$/.test(d.name));
    for (const v of c.variants) blocks.push({where: c.variants.length > 1 ? `${where} (${v.name})` : where, src: v.src, devices});
  }
  let k = 0;
  for (const b of blocks) {
    const file = `${tmp}/block${++k}.c`;
    let src;
    try { src = I.toC(b.src, b.devices); }
    catch (e) { ok(false, `${b.where}: the program cannot be turned into C`, e.message); continue; }
    await Deno.writeTextFile(file, src);
    // options that gcc 13 (Ubuntu 24.04, the Check workflow) has too
    const r = await sh(CC, [...ARCH, '-funsigned-char', '-std=gnu11', '-fsyntax-only', `-I${tmp}/inc`, '-Werror=implicit-function-declaration',
      '-Werror=int-conversion', file]);
    ok(r.code === 0, `${b.where}: gcc compiles the program`, r.stderr.split('\n').filter(l => /error/.test(l)).slice(0, 3).join(' '));
  }
  console.log(`block programs: ${blocks.length} compiled with gcc`);
}

// --- 3. printf against the SDK's printf.c ------------------------------------------------------
{
  let source = null;
  const sdk = Deno.env.get('PICO_SDK_PATH');
  if (sdk) source = await Deno.readTextFile(`${sdk}/src/rp2_common/pico_printf/printf.c`).catch(() => null);
  if (!source) {
    const url = `https://raw.githubusercontent.com/raspberrypi/pico-sdk/${PICO_SDK}/src/rp2_common/pico_printf/printf.c`;
    source = await fetch(url).then(r => (r.ok ? r.text() : null)).catch(() => null);
  }
  if (!source) {
    // in CI, printf must be tested; elsewhere, without a network and a PICO_SDK_PATH, it is left out
    if (Deno.env.get('CI')) ok(false, `printf.c of the Pico SDK ${PICO_SDK} could be downloaded`);
    else console.log('printf: printf.c of the Pico SDK is not here (no PICO_SDK_PATH, no network): left out');
  } else {
    await Deno.mkdir(`${tmp}/pp/pico`, {recursive: true});
    await Deno.writeTextFile(`${tmp}/pp/printf.c`, source);
    await Deno.writeTextFile(`${tmp}/pp/pico.h`, '#include <stdbool.h>\n#include <stdint.h>\n#include <stddef.h>\ntypedef unsigned int uint;\n#define WRAPPER_FUNC(x) pp_##x\n#define __printflike(a, b)\n');
    await Deno.writeTextFile(`${tmp}/pp/pico/printf.h`, '#include <stdarg.h>\n#define PICO_PRINTF_ALWAYS_INCLUDED 1\nint vfctprintf(void (*out)(char character, void *arg), void *arg, const char *format, va_list va);\n');
    const CONVS = 'diuxXobcs%', LENS = m32 ? ['', '', '', 'hh', 'h', 'l', 'll', 'z', 'j', 't'] : ['', '', '', 'hh', 'h', 'll'];
    const utf8 = t => String.fromCharCode(...new TextEncoder().encode(t));
    const TEXTS = ['', 'a', 'hello', 'with space', 'tab\there', utf8('µs'), 'a string of more than thirty-two characters'];
    const intIn = (bits, signed) => {
      const v = value([null, bits, signed]);
      return bits === 64 ? v : Number(v);
    };
    const cStr = b => `"${[...b].map(ch => { const c = ch.charCodeAt(0); return c >= 32 && c < 127 && ch !== '"' && ch !== '\\' && ch !== '?' ? ch : `\\${c.toString(8).padStart(3, '0')}`; }).join('')}"`;
    const cases = [];
    for (let k = 0; k < N; k++) {
      let fmt = '';
      const vals = [], args = [];
      for (let n = 1 + Math.floor(rnd() * 3); n > 0; n--) {
        fmt += pick(['', '', ' ', 'x=', '|', '\n', 'ab']);
        const conv = pick(CONVS.split(''));
        let spec = '%';
        for (const f of '-0+ #') if (rnd() < 0.2) spec += f;
        const w = rnd();
        if (w < 0.35) spec += String(Math.floor(rnd() * 41));
        else if (w < 0.5) { spec += '*'; const x = Math.floor(rnd() * 61) - 30; vals.push(x); args.push(`${x}`); }
        const p = rnd();
        if (p < 0.05) spec += '.';
        else if (p < 0.35) spec += `.${Math.floor(rnd() * 41)}`;
        else if (p < 0.45) { spec += '.*'; const x = Math.floor(rnd() * 61) - 20; vals.push(x); args.push(`${x}`); }
        const len = 'cs%'.includes(conv) ? '' : pick(LENS);
        spec += len + conv;
        fmt += spec;
        if (conv === '%') continue;
        if (conv === 's') { const t = pick(TEXTS); vals.push(t); args.push(cStr(t)); continue; }
        if (conv === 'c') { const x = Math.floor(rnd() * 300) - 20; vals.push(x); args.push(`${x}`); continue; }
        const signed = 'di'.includes(conv), big = len === 'll' || len === 'j', longish = 'lzt'.includes(len) && len !== '';
        const type = big ? (signed ? 'long long' : 'unsigned long long') : longish ? (signed ? 'long' : 'unsigned long') : (signed ? 'int' : 'unsigned int');
        // a value of the size the conversion reads; sometimes of the other signedness (a same-size mix)
        const x = intIn(big ? 64 : 32, rnd() < 0.5 ? signed : !signed);
        vals.push(x);
        args.push(big ? `(long long)${BigInt.asIntN(64, BigInt(x))}LL` : `(${type})${x}${x < 0 ? '' : 'u'}`);
      }
      fmt += pick(['', '\n', '.']);
      cases.push({fmt, vals, args});
    }
    const prog = ['#include <stdio.h>', '#include <stdarg.h>', 'int vfctprintf(void (*out)(char, void *), void *arg, const char *format, va_list va);',
      'static char out[4096]; static int on;', 'static void put(char c, void *a) { (void)a; if (on < 4000) out[on++] = c; }',
      'static int t(const char *fmt, ...) { va_list va; va_start(va, fmt); on = 0; int r = vfctprintf(put, 0, fmt, va); va_end(va); return r; }',
      'static void show(int r) { printf("%d:", r); for (int i = 0; i < on; i++) printf("%02x", (unsigned char)out[i]); printf("\\n"); }',
      'int main(void) {', ...cases.map(c => `  show(t(${cStr(c.fmt)}${c.args.map(a => `, ${a}`).join('')}));`), '  return 0;', '}', ''].join('\n');
    await Deno.writeTextFile(`${tmp}/pp/cases.c`, prog);
    const cc = await sh(CC, [...ARCH, '-funsigned-char', '-std=gnu11', '-w', `-I${tmp}/pp`, '-o', `${tmp}/pp/cases`, `${tmp}/pp/cases.c`, `${tmp}/pp/printf.c`]);
    ok(cc.code === 0, 'printf.c of the Pico SDK compiles with gcc', cc.stderr.split('\n').slice(0, 4).join(' '));
    if (cc.code === 0) {
      const got = (await sh(`${tmp}/pp/cases`, [])).stdout.trim().split('\n');
      const hex = s => [...s].map(ch => ch.charCodeAt(0).toString(16).padStart(2, '0')).join('');
      let bad = 0;
      cases.forEach((c, k) => {
        const r = I.formatPrintf(I.readFormat(c.fmt).items, c.vals, 0);
        const mine = `${r.count}:${hex(r.text)}`;
        if (mine !== got[k]) { bad++; if (bad <= 5) ok(false, `printf(${JSON.stringify(c.fmt)}, ${c.args.join(', ')}) as the SDK's printf.c`, `widget ${mine}, printf.c ${got[k]}`); }
      });
      ok(bad === 0, `printf: ${cases.length} random formats as the SDK's printf.c (${PICO_SDK}) prints them`, `${bad} differ`);
      console.log(`printf: ${cases.length} random formats against the SDK's printf.c, ${bad} differ`);
    }
  }
}

// --- 4. the parser: C as people write it -----------------------------------------------------------
{
  const r4 = stream((SEED + 4) % 2147483648);   // a stream of its own: 1 and 3 keep their cases
  const one = list => pick(list, r4);
  const CASTS = [...TYPES.map(t => t[0]), 'uint', 'absolute_time_t', 'const uint8_t', 'volatile int16_t', ...(m32 ? ['size_t'] : [])];
  const LITERALS = ['0', '1', '2', '7u', '0x7F', '0xFF', '0x80000000', '0xFFFFFFFF', '2147483647', '2147483648', '4294967295u', '017', '0b1011',
    '1ull', '9223372036854775807LL', "'a'", "'\\n'", "'\\377'", "'\\x41'", 'INT_MAX', 'INT_MIN', 'UINT8_MAX', 'INT64_MIN', 'true',
    ...(m32 ? ['100L', '5ul'] : [])];
  const ASSIGN = ['=', '+=', '-=', '*=', '/=', '%=', '<<=', '>>=', '&=', '|=', '^='];
  // text in front of an expression: a space where the two would make ++ or --
  const glue = (front, e) => front + (/[-+]$/.test(front) && /^[-+]/.test(e) ? ' ' : '') + e;
  // an expression that changes nothing, without the parentheses of 1
  function bare(vars, d) {
    const r = r4();
    if (d <= 0 || r < 0.22) return r4() < 0.7 ? one(vars).name : one(LITERALS);
    if (r < 0.36) return glue(one(['-', '~', '!', '+']), bare(vars, d - 1));
    if (r < 0.5) return `(${one(CASTS)})${bare(vars, d - 1)}`;
    if (r < 0.58) return `${bare(vars, d - 1)} ? ${bare(vars, d - 1)} : ${bare(vars, d - 1)}`;
    if (r < 0.63) return `(${bare(vars, d - 1)})`;
    return `${bare(vars, d - 1)} ${one(BIN)} ${bare(vars, d - 1)}`;
  }
  // a statement that changes some of the variables (the second half): each at most once, and not read otherwise
  function changing(vars) {
    const reads = vars.slice(0, vars.length >> 1), free = vars.slice(vars.length >> 1);
    const take = () => (free.length ? free.splice(Math.floor(r4() * free.length), 1)[0].name : null);
    function assignment(d) {   // an assignment expression: an assignment needs no parentheses here
      const t = d > 0 && r4() < 0.7 ? take() : null;
      if (!t) return operand(d);
      return `${t} ${one(ASSIGN)} ${r4() < 0.4 ? assignment(d - 1) : operand(d - 1)}`;
    }
    function operand(d) {      // an operand: an assignment only in parentheses
      const r = r4();
      if (d <= 0 || r < 0.25) return bare(reads, 0);
      if (r < 0.5) {
        const t = take();
        if (t) return glue(one(['', '', '-', '~', '!', `(${one(CASTS)})`, `(${one(CASTS)})-`]), one([`${t}++`, `${t}--`, `++${t}`, `--${t}`]));
      }
      if (r < 0.6) return `(${assignment(d - 1)})`;
      if (r < 0.7) return `${operand(d - 1)} ? ${assignment(d - 1)} : ${operand(d - 1)}`;
      if (r < 0.8) return glue(one(['-', '~', '!']), operand(d - 1));
      return `${operand(d - 1)} ${one(BIN)} ${operand(d - 1)}`;
    }
    const d = 1 + Math.floor(r4() * 3);
    return r4() < 0.15 ? `${assignment(d)}, ${assignment(d)}` : assignment(d);
  }

  // a. and b.: values
  const A = [], B = [];
  for (let k = 0; k < N / 2; k++) {
    const {vars, decls} = variables(2 + Math.floor(r4() * 3), r4);
    const e = bare(vars, 1 + Math.floor(r4() * 4));
    A.push({decls, stmt: `unsigned long long r = (unsigned long long)(${r4() < 0.1 ? `${bare(vars, 1)}, ${e}` : e});`, outs: ['r']});
  }
  for (let k = 0; k < N / 2; k++) {
    const {vars, decls} = variables(4 + Math.floor(r4() * 3), r4);
    B.push({decls, stmt: `${changing(vars)};`, outs: vars.map(v => v.name)});
  }
  const results = [[await againstGcc(A, 'parser_values'), A, 'expressions without parentheses'],
    [await againstGcc(B, 'parser_changes'), B, 'statements that change variables']];
  for (const [r, cases, what] of results) checkAgainstGcc(r, cases, what);

  // c. accepted or rejected
  const C = [];
  const tokens = s => s.match(/0[xXbB]\w+|\d\w*|'(?:\\.|[^'\\])+'|[A-Za-z_]\w*|<<=|>>=|\+\+|--|&&|\|\||[-+*/%&|^=!<>]=|<<|>>|[-+*/%&|^=!<>~?:;,()]/g);
  const PUT = ['(', ')', '-', '+', '*', '&', '=', '==', '?', ':', ',', ';', '!', '++', '--', '<<', '1', 'v0', '(uint)', '(int8_t)'];
  for (const s of [...B, ...A.slice(0, N / 4)]) {
    const t = tokens(s.stmt), i = Math.floor(r4() * t.length), r = r4();
    if (r < 0.3) t.splice(i, 1);
    else if (r < 0.5) t.splice(i, 0, t[i]);
    else if (r < 0.7 && i + 1 < t.length) [t[i], t[i + 1]] = [t[i + 1], t[i]];
    else t.splice(i, 0, one(PUT));
    C.push({decls: s.decls, stmt: t.join(' ')});
  }
  for (let k = 0; k < N / 8; k++) {
    const {vars, decls} = variables(3, r4);
    const [a, b, c] = vars.map(v => v.name), e = bare(vars.slice(2), 1), T = one(CASTS);
    C.push({decls, stmt: `${one([`${a} || ${b} = ${e}`, `(${T})${a} = ${e}`, `${a} + 1 = ${e}`, `-${a} = ${e}`, `${a}++ = ${e}`, `++${a}++`,
      `(${a} = 1) = ${e}`, `${c} ? ${a} : ${b} = ${e}`, `${a} ? ${b} : ${c} += ${e}`, `(${a}) = ${e}`, `(${a})++`, `++(${a})`, `${a}++ ++`,
      `(${a} ? ${b} : ${c})++`, `${a} = ${b} = ${e}`, `${a} = - ${b}++`, `${a} = (${T})${b} += 1`, `${a} = !${b} = 1`, `${a} =+ ${e}`,
      `${a} = ${b}+++${c}`])};`});
  }
  // the widget (undefined_behavior: permit, where changing a variable twice is no build error)
  for (const c of C) {
    try { compile(`int main(void) {\n  ${c.decls}\n  ${c.stmt}\n  return 0;\n}`, {ub: 'permit'}); c.widget = true; }
    catch (e) { c.widget = false; c.why = e.message; }
  }
  // gcc: a function per case, the statement and the closing brace on lines of their own
  const PRELUDE = ['#include <stdint.h>', '#include <stdbool.h>', '#include <stddef.h>', '#include <limits.h>', 'typedef unsigned int uint;',
    'typedef uint64_t absolute_time_t;'];
  const strict = file => [...ARCH, '-funsigned-char', '-std=c2x', '-pedantic-errors', '-fsyntax-only', file];
  const lines = [...PRELUDE], lineOf = new Map();
  C.forEach((c, k) => {
    lines.push(`static void t${k}(void) {`, `  ${c.decls}`, `  ${c.stmt}`);
    lineOf.set(lines.length, k);
    lines.push('}');
    lineOf.set(lines.length, k);
  });
  await Deno.writeTextFile(`${tmp}/accept.c`, lines.join('\n') + '\n');
  const all = await sh(CC, strict(`${tmp}/accept.c`));
  const rejected = new Set();
  for (const l of all.stderr.split('\n')) {
    const m = /accept\.c:(\d+):\d+: error:/.exec(l);
    if (m && lineOf.has(Number(m[1]))) rejected.add(lineOf.get(Number(m[1])));
  }
  ok(rejected.size > C.length / 10 && rejected.size < C.length * 0.9, 'gcc rejects some of the random statements and accepts others', `${rejected.size} of ${C.length} rejected`);
  // where the widget decides otherwise, gcc once more on the case alone: an error can spill over into the next case
  let both = 0, skipped = 0;
  const bad = [];
  for (const [k, c] of C.entries()) {
    // left out on purpose: what the widget does not support, and labels (`v1 : ;`: the widget has no goto)
    if (!c.widget && (/not supported in this widget/.test(c.why) || /^[A-Za-z_]\w*\s*:/.test(c.stmt))) { skipped++; continue; }
    let gcc = !rejected.has(k);
    if (gcc !== c.widget) {
      await Deno.writeTextFile(`${tmp}/one.c`, [...PRELUDE, 'void t(void) {', `  ${c.decls}`, `  ${c.stmt}`, '}', ''].join('\n'));
      gcc = (await sh(CC, strict(`${tmp}/one.c`))).code === 0;
    }
    if (gcc !== c.widget) bad.push(`gcc ${gcc ? 'accepts' : 'rejects'}, the widget ${c.widget ? 'accepts' : `rejects (${c.why})`}: ${c.decls} ${c.stmt}`);
    else if (!gcc) both++;
  }
  ok(bad.length === 0, `the widget accepts and rejects the statements gcc accepts and rejects (${C.length - skipped})`, `${bad.length} differ:\n  ${bad.slice(0, 8).join('\n  ')}`);
  const [ra, rb] = results.map(([r]) => r);
  console.log(`parser: ${A.length} expressions without parentheses (${ra.values} values, ${ra.both} undefined behaviour), ${B.length} statements that change variables (${rb.values} values, ${rb.both} undefined behaviour), as gcc; ${C.length} statements accepted or rejected as gcc does (${both} rejected by both, ${skipped} left out: not supported in this widget)`);
}

await Deno.remove(tmp, {recursive: true});
for (const f of failed) console.log(`FAIL ${f}`);
console.log(`${passed} ok, ${failed.length} failed`);
if (failed.length) Deno.exit(1);
