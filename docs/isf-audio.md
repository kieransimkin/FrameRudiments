# Trusted ISF audio generators and feedback

Render a **reviewed local** [ISF 2 audio generator](https://docs.isf.video/primer_chapter_8.html)
as a compositable layer. [ISF image and footage filters](isf-filters.md) add an explicit pinned `inputImage` texture. [Timed ISF transitions](isf-transitions.md) add two pinned images and host-driven progress. The [22-shader audio bank](https://kieransimkin.github.io/FrameRudiments/isf-bank/) compares the bundled audio-reactive designs and shows persistent feedback versus the same shader without memory. The [Signal Prism gallery](https://kieransimkin.github.io/FrameRudiments/isf-audio/)
renders the bundled shader with audio response on and off using the same
*Star Lights Glow (Mystery Liquid Kick)* excerpt. Install
`framerudiments[gpu,scope]` and use a working OpenGL 3.3 context.

```json
{
  "id": "prism",
  "type": "sonic-visualiser",
  "mode": "isf-audio",
  "bounds": [60, 60, 960, 960],
  "isf_audio": {
    "shader": {"path": "isf-audio-prism.fs", "sha256": "<full shader SHA-256>"},
    "trusted_shader": true,
    "controls": {"response": 1.0}
  }
}
```

When a shader declares an audio texture, use an original, pinned two-channel source at its native sample rate. Audio
textures have two rows, left then right in ISF coordinates. A waveform samples
the most recent declared number of source samples in chronological order,
with zero at 0.5. The FFT uses a 2048-sample Hann window and linear frequency
bins, excluding Nyquist. Reduced texture widths pool each frequency interval
by peak amplitude; one waveform column, by contrast, represents one sample,
not RMS. At an excerpt start, the missing history is silent. The visual inputs
are taken before encoded output fades. No beat estimation or stem separation
is needed by the shader.

The host exposes `TIME` (source seconds relative to the excerpt),
`FRAMEINDEX` (source elapsed time at project FPS), `TIMEDELTA`, `PASSINDEX`, `RENDERSIZE` and
`isf_FragNormCoord`. Excerpt repeats reset the source clock and PCM history.
It supports up to 64 declared inputs, including up to four
`audio`/`audioFFT` inputs and four image inputs. Numeric, colour and event
uniforms do not consume sampler slots. Bound images, audio textures,
imported stills and named pass targets still share the portable 16-slot
limit. [OpenGL 3.3 lists texture units and uniform components separately](https://registry.khronos.org/OpenGL/specs/gl/glspec33.core.pdf#page=335). Supply values for controls without defaults. ISF `IMG_NORM_PIXEL`, `IMG_PIXEL`, `IMG_SIZE` and their two
current-coordinate helpers use only the declared audio textures.

## Named passes and persistent feedback

The [ISF multipass model](https://docs.isf.video/ref_multipass.html) is supported
with up to twelve passes. The subset accepts a named target, optional
`PERSISTENT` boolean and optional `FLOAT` boolean for 32-bit RGBA. Each
dimension uses a [bounded static expression](#static-pass-dimensions). A final unnamed pass
renders to screen. Set `FLOAT: true` on the final unnamed pass to draw into
a full-size RGBA32F surface before converting to RGBA8 for composition. That
surface is transient, is not bound as a shader input, and is included in the
working texture estimate. If the last pass is named, the host displays its texture
without re-running that shader.

```json
"PASSES": [
  {"TARGET": "inkTrail", "PERSISTENT": true, "FLOAT": true,
   "WIDTH": "$WIDTH/2", "HEIGHT": "$HEIGHT/2"},
  {}
]
```

A named pass reads the previously finished texture while it writes a
different texture. Later passes see the new result. A transient target is
transparent until written each frame; a persistent target starts transparent
at the source excerpt start. Feedback evolves once per **source frame** at
project FPS; multiple temporal samples within that frame reuse it. Backward
seeks and excerpt repeats reconstruct prior states, using bounded in-memory
checkpoints when available. Checkpoints are limited to 32 MiB and feedback
to 72,000 source frames. There is no fixed total texture-memory ceiling.
The catalogue reports `working_texture_bytes` before image/audio bindings;
the renderer includes the configured input textures in its estimate. Driver
allocation overhead and CPU checkpoints are separate.

For a fully checked `PASSINDEX` chain, transient targets that are sampled
only after their write can share same-size, same-format storage once all
reads are finished. The proof is conservative: target reads in helpers or
outside the checked chain fall back to separate textures, and a target
read during or before its own write keeps ping-pong storage. Persistent
targets always keep both feedback textures. Pooling changes allocation,
not pass resolution or colour precision.

Some older effects read a pass into a same-named local, for example
`vec4 inkTrail = IMG_NORM_PIXEL(inkTrail, uv);`. The initializer samples
the named texture; subsequent reads in that block see a read-only
`vec4` snapshot instead. This is supported in the fragment's main body
for a single `IMG_PIXEL` or `IMG_NORM_PIXEL` call on the same pass target.
It does not create a sampler, shadow image inputs or controls, or change
which target texture is bound at the start of a pass.

## Pin a calendar clock

Shaders that read [ISF `DATE`](https://docs.isf.video/ref_variables.html#date),
such as VIDVOX Digital Clock, need a UTC timestamp on the layer:

```json
"date_start_utc": "2026-12-31T23:59:59.750Z"
```

Set it beside `shader` inside `isf_audio`. It is the calendar time at the
first frame of the excerpt; `DATE` advances with the existing source clock.
The vector contains year, month (1–12), day and seconds since midnight.
Every pass receives the same timestamp, and seeking or repeating the
excerpt reproduces it without reading the machine clock. The catalogue
flags shaders that need this setting in `requires_date_start_utc`.

## Find compatible shaders without executing them

```sh
python -m framerudiments.isf_catalogue examples/isf-bank
python -m framerudiments.isf_catalogue examples/isf-feedback
python -m framerudiments.isf_catalogue path/to/local-shader-collection
```

The catalogue inspects up to 512 local `.fs`, `.isf`, or `.frag` files
at a time. It returns compatible-subset candidates, exact file hashes,
persistent use, detected control flow, missing defaults and rejection reasons. Static admission does
not prove that GLSL compiles on your driver. It neither opens GL nor approves
any asset for execution.

**Trust boundary:** review every shader and pin the exact byte hash before
enabling it. The bounded source validator is **not** a driver sandbox.
No downloaded or untrusted asset should be marked trusted. The shader body
needs one `void main()` (or `void main(void)`) and explicit `gl_FragColor` assignments. When a shader writes output channel by channel, it must assign all four channels on every path. A branch may write
the output directly, including an `if (PASSINDEX == 0)` feedback pass with
an `else` present pass. An `if` or `else` arm can be a braced block or one
statement. Unbraced declarations are excluded; `else` binds to the nearest
unmatched `if` as in GLSL. Flat `else if` chains can have up to 20
conditions, plus an optional final `else`. Genuinely nested blocks are still
depth-limited. Counted loop bodies normally require braces; a legacy fixed
float loop may also use a single nested counted loop as its body.

A counted `for` uses a local integer counter. It can declare the counter in
its header or initialize an existing writable integer in that function, as in
`int i; for (i=0; i<4; ++i) { ... }`. An existing counter keeps its actual
exit value, including when the loop breaks. An increasing loop uses
`<` or `<=` with `i++` or `++i`; a decreasing loop uses `>` or `>=`
with `i--` or `--i`. Its bounds can be signed decimal literals or previously declared
global `const int` values initialized by a single signed decimal literal.
Bounds must be between −32,767 and 32,767, and the loop must run exactly
1–16 times. A stop bound can also be a checked integer control with
finite choices or a declared minimum and maximum, or an integer local set
once directly from that control. The full declared range must guarantee
1–32 iterations, and the work and index checks use the largest possible
count. God Rays qualifies with all three sample counts (5, 10 and 25).
The Constellation Memory demo uses the same check to offer four, six or
eight audio-lit motes, with six as its default.
Legacy float headers such as `for (float i = -1.0; i <= 1.0; ++i)`
are allowed for a newly declared counter, whole-number float literals and
unit increments/decrements. Each loop still needs 1–16 iterations, and its
numbers are exactly representable at these bounds. Fractional or variable
float bounds, non-unit increments, and using a float directly as an array
or vector index remain out of scope.
Nested loops still pay their combined worst-case work. A counter cannot be
assigned within its loop body. Inputs remain read-only. A mutable local may be declared without an
initializer. A vector may be filled one component at a time. Reading a
component, or applying a compound operation to it, requires assignment on every
path that reaches that operation. Reading the whole vector requires all its
components. Swizzles and literal indices such as `colour[0]` refer to the
same component. `colour[i]` is allowed when `i` is the immutable counter
of an enclosing counted loop and every value it can take lies within the
vector. This also works for reads of a vector-valued global alias.
Every possible component has to be initialized before a read or compound
write. A variable-index assignment establishes a new initialized component
only if the counter can take exactly one value. Vectors still reject
arbitrary indices and index arithmetic. Constant locals
still need an initializer. A counted loop may establish a value because it
runs at least once; a branch
without a corresponding assignment on every outcome may not. Initialized
locals support bounded compound operations, including single-component writes.
A local declaration may group up to twelve names of the same type, in
left-to-right initialization order. Standalone braced blocks use the
same nesting limit as branch bodies: locals stay inside the block,
while assignments to outer locals remain visible.

The ISF subset includes square `mat2`, `mat3` and `mat4` values in
locals, constants and helper signatures, with fixed-size constructors,
arithmetic, `transpose`, `determinant` and `matrixCompMult`. A fully
initialized matrix can be read by a single literal column index, such as
`basis[0]`. Assign a matrix as a whole; writing individual columns and indexing
a matrix by a variable remain outside this subset.

`gl_FragCoord` is read-only and has OpenGL’s bottom-left pixel origin and
half-pixel centres in the current pass. Use `gl_FragCoord.xy / RENDERSIZE`
for pass-normalised coordinates. Inside a fixed counted loop, `break`
exits the innermost loop and `continue` skips the rest of its current
iteration. The validator still charges the maximum iteration count, and
keeps only values initialized on every possible path out of the loop.
Side-effect-free numeric calls may stand alone when a legacy shader
discards their result; those calls are still charged. Dynamic loops,
returns from `main`, general macros and wall-clock variables remain outside
this subset.

Reviewed shaders can define up to 16 typed helper functions. Helpers take up
to twelve value or `sampler2D` parameters. Value parameters are local copies:
an unqualified or explicit `in` parameter can change inside the helper
without changing the caller. A helper can reuse the name of a declared
scalar or vector input for a value parameter, as Dreamy does with
`progress`. That parameter hides the uniform only inside the helper;
built-in host names and sampler names still cannot be shadowed.
`const` (or `const in`) parameters and all samplers are read-only. `out` and `inout` remain unsupported. A helper can return from
a branch, but every reachable path must return a value. Only paths that
continue contribute to the definite-assignment check. Helpers may reference
host inputs and call an earlier helper or one with a typed prototype
already in scope. Place a prototype such as `vec2 wrap_ink(vec2);` before
the call and supply one definition with the same return type, parameter
types and qualifiers. Parameter names are optional in prototypes and
required in definitions. This also supports putting the definitions after
`main`. Missing definitions, mismatches, overloads and direct or indirect
recursion are rejected. Each call pays the full transitive work of the
helper, even inside loops and branches.
ISF also caps source at 4,096 tokens, each function body at 3,072 tokens,
and expanded expression work at 8,192 tokens after charging loop iterations
and called helpers. The existing expanded statement and call limits still
apply; the separate GL Transitions validator retains its original limits.
Up to eight typed global constants may be declared before `main`,
including between helpers. A helper can see only the constants preceding
its definition. Constant initializers can use literals, value constructors
and earlier constants, not uniforms, texture lookups or helpers.

Some existing ISF fragments instead declare values derived from host
uniforms, such as `float ratio = RENDERSIZE.x / RENDERSIZE.y;`.
FrameRudiments supports up to eight such **read-only global aliases**
before `main`. Initializers can read earlier constants and aliases,
non-texture host inputs such as `TIME`, `RENDERSIZE` and transition
`progress`, and use the bounded numeric built-ins. They cannot sample a
texture or call a user-defined helper. Reads are lowered to checked
helper calls, so they use the current pass's uniforms and count towards
the same transitive work and nesting limits. A typed value parameter can
reuse the name of an alias declared before that helper: references within
the helper then use its parameter, while references elsewhere still
read the alias. The parameter is not callable and a `const` parameter
stays read-only. Aliases themselves cannot be reassigned or called, and
a sampler parameter cannot hide an alias. No mutable global state is admitted.

For numeric helper signatures, the desktop adapter also accepts
`highp`, `mediump` and `lowp` on the result and on input parameters.
It removes those precision hints without changing the typed signature,
including when a prototype precedes its definition. Output parameters,
precision-decorated global variables and sampler precision hints remain
unsupported.

A bounded helper family may share one name across the signatures
`vec2 f(vec2)`, `vec3 f(vec3)` and `vec4 f(vec4)`. Each variant counts
toward the sixteen-definition limit; variants must be defined before
`main` and before calls that need them. GLSL chooses the variant from the
argument type. The checker validates every body and charges a call at
the worst work and nesting cost of any variant. Overloaded prototypes,
mixed input/result types and calls from one variant to the same family
remain unsupported.

### Palette tables

A helper or `main` can declare a one-dimensional local array of 1–16
scalar or vector values, with at most 64 declared elements per function.
Write complete elements one at a time. An index must be a decimal literal
or a proved in-range counter of an enclosing fixed loop. Literal and
loop-counter access reject out-of-range indices; each possible element
must be initialized before a read or compound write.

A read can also use a named integer or that name plus or minus a literal
offset of up to 16, such as `colours[ix + 1]`. If the value is not a
proved loop counter, all elements must be initialized first. FrameRudiments
adds an integer clamp that keeps in-range lookups unchanged and selects the
nearest edge for indices that would otherwise be out of bounds. The offset
is applied after clamping to avoid arithmetic overflow.

A table can also be initialized with a same-type array constructor:
`const vec2 palette[2] = vec2[2](vec2(0.125), vec2(0.5));`.
The constructor may omit its length as `vec2[]`, but the declaration must
specify it, and the constructor must supply exactly that many elements.
This works for mutable or constant local tables and constant global tables.
Global tables are read-only, share the eight-global-constant limit, and may
contain at most 64 elements in total. Their initializers may use literals,
numeric and vector constructors, and earlier non-array constants, not
uniforms or other arrays. An uninitialized legacy array at file scope can
also be used as a scratch table if exactly one function uses it. FrameRudiments
moves its declaration into that function and applies the same initialization,
index and work checks on every invocation. There is no shared global storage
or cross-call state. These legacy declarations may contain at most 64 elements
in total and still count toward the owning function's local storage limit.
Arbitrary indexed writes, whole-array copies, array parameters and nested
arrays remain unsupported. Inserted bounds checks count toward the work limit.

### Schedule momentary events

An ISF `event` input is a momentary trigger, not a toggle. In offline
renders, list exactly when it fires under the layer's `isf_audio.events`.
For example, this excerpt of project JSON triggers the
[Feedback Prism](../examples/isf-filters/feedback-prism.fs) shader twice:

```json
"events": {
  "resetPrism": [125, 294]
}
```

These are zero-based source frame indices measured from the start of the
selected audio excerpt using the project's FPS, not absolute media frames
or seconds. The corresponding bool uniform is true for every pass of each
scheduled source frame and false on all other frames. An omitted or empty
schedule stays false. Events re-fire on excerpt repeats and at their
original indices when persistent history is rebuilt after a seek. An event
does not clear history automatically: the shader decides how to respond.
Only declared event names are accepted, with strictly increasing integer
indices inside the excerpt and at most 4,096 pulses per layer. Name them
under `events`, not `controls`; they do not take a default or a range.
The catalogue reports their names under `event_inputs`. Frame reports
show which fired under `active_events`.

### Desktop directives and fixed vertex profiles

The ISF adapter recognises numeric `#define NAME 0.5` aliases and the
desktop branches of exactly `#ifdef GL_ES`, `#ifndef GL_ES` and
`#if __VERSION__ <= 120`, with balanced `#else`/`#endif`. It resolves them
before its existing source checks. It still rejects includes, general macros,
user-supplied version declarations and other directives, including unsupported
directives in inactive branches. Inside a checked block, surplus semicolons
are counted against the work budget and removed without changing control flow.
Local numeric declarations may carry one `highp`, `mediump` or `lowp`
hint, which is removed before compilation; the renderer uses desktop
precision, not mobile quantisation. Global precision statements and extra
executable statements after a guaranteed exit are still rejected.
The separate GL Transitions grammar is unchanged.

A few older effects declare `float distance(vec2, vec2)`,
`float sign(vec2, vec2, vec2)`, or `float round(float)` as shader helpers.
The adapter gives those signatures private names so their original maths
does not collide with a desktop builtin. Different arities are left alone:
a shader can use its three-argument triangle `sign` and GLSL's unary
`sign` together. Helper visibility, non-recursion, and work checks still
apply. General overload resolution for shader-defined helpers is not supported.

An explicitly initialised numeric local can reuse a declared value control,
a shader helper's name, or the legacy local name `distance`. Its initializer
still sees the outer binding; later statements use the local value. The outer
control remains read-only, and the local cannot be called like a function.
Timed host names, resource names, and uninitialised shadow declarations are
not part of this compatibility rule.

The [ISF vertex companion convention](https://docs.isf.video/ref_converting.html)
pairs a fragment with a same-name `.vs` file. A supported project pins the
companion explicitly under the same `isf_audio` settings, beside `shader`:

```json
"vertex": {
  "path": "Sharpen RGB.vs",
  "sha256": "28ef3314b843aeaccea752f74a8e9b41fe095c1bfdd875b32fb4079f7113b675"
}
```

Only exact reviewed companion digests are recognised. FrameRudiments generates
its own fixed vertex program for that profile instead of compiling the companion
bytes. Profiles cover clamped pixel neighbours, variable pixel spread,
morphology offsets, rotated coordinates, and the separable sampling taps
used by Fast Blur, Bloom, Edge Blur, Gloom, Glow, Glow-Fast and Multi Pass
Gaussian Blur. The host supplies their read-only `texOffsets[3]` or
`texOffsets[5]` varying at the declared size. Tap direction, radius and
pixel scale follow the current pass. Where the reviewed companion left
an offset unwritten, the fixed profile supplies the centre coordinate
rather than an undefined value. Sorting Smear uses the pixel-neighbour
profile, not a blur recipe.

Four more pinned profiles cover feedback and geometry:

| Upstream effect | Fixed host behaviour |
| --- | --- |
| Life | One-pixel neighbours in pixel coordinates for the saved state. |
| Optical Flow Distort | Clamped four-pixel neighbours in normalized coordinates for the feedback mask. |
| 3d Rotate | A perspective-projected quad controlled by `xrot`, `yrot`, `zrot` and `zoom`. Rotation values are in half-turns, as in the companion. |
| Vertex Manipulator | A quad positioned by `topleft`, `topright`, `bottomleft` and `bottomright` in pass pixels, measured from the lower left. |
| v002 Light Leak | A read-only 2 × 2 rotation matrix driven by the declared `angle` in degrees. |

The geometry profiles move the draw area; the fragment still chooses how
to sample the image. For Vertex Manipulator, a full-frame 1920 × 1080 quad
uses `[0,1080]`, `[1920,1080]`, `[0,0]` and `[1920,0]` respectively.
These profiles validate their declared control types even when the fragment
does not declare additional varyings. For Light Leak, the legacy float
control named `length` stays `length` in project JSON. The adapter
gives its reads a private uniform name, so GLSL calls to `length(...)`
still mean the built-in. Other built-in names remain reserved.

Other vertex files remain unsupported. The catalogue pairs a same-name
`.vs` if present and reports its SHA-256 and profile; it never grants trust.
Changing the file or line endings changes its pin.

### Static pass dimensions

The runtime supports up to **12 ordered passes**, with at most **16 sampler
slots** shared by named targets and audio/image inputs. See the
[ISF pass specification](https://docs.isf.video/ref_json.html#passes-and-target)
for the format. FrameRudiments accepts positive fixed pixel counts (integers
or integral decimal strings), and bounded expressions such as
`$WIDTH / 3.0`, `floor($HEIGHT * 0.25)` and
`max(floor($HEIGHT * 0.02), 1.0)`. It evaluates static dimensions exactly,
rounds down and clamps to at least one pixel. `max` accepts its fixed
minimum on either side. Dimensions can also use a non-timed numeric control:
`$trailCount` for a fixed pixel count with declared bounds within 1–2048,
or `max(8, floor($WIDTH * $historyScale))` for an axis scale bounded by 0–1.
The catalogue probes the declared maximum; a render allocates once using
the actual configured value. Axes cannot reference each other or timed
inputs. The legacy lowercase `persistent` flag is recognised, but combining
both spellings in one pass is an error. A pass `DESCRIPTION` is kept as
metadata, including on the final unnamed output pass. Dimensions, sampler
counts and deterministic feedback replay remain bounded.

The [footage gallery](https://kieransimkin.github.io/FrameRudiments/isf-filters/)
includes a ten-pass prism: one floating-point state pixel, eight history
buffers at one-third resolution, and a full-resolution composite.

### Upstream compatibility

Against the [pinned VIDVOX ISF-Files collection](https://github.com/Vidvox/ISF-Files/tree/395072d48b3ce7351ccb20a5fda54470591324df/ISF),
the same static catalogue at its default 512 × 512 pass-sizing probe went
from 29 to 68 of 327 matches with typed helpers. Checked deferred assignments
and native pixel coordinates then raised it to 81. Desktop compatibility
and fixed vertex profiles raised the count to 93 of 327, after correcting
two unsupported companions the original scan ignored. The extended pass
layouts brought that to 99. Single-statement branches and checked helper
returns brought that to 116. Component-by-component assignment and literal
vector indexing brought that to 131. Additional named image inputs now
brought the count to 138. Pinned imports and checked output channels now
brought the count to 151. Larger checked shader bodies and flat dispatch
took it to 158. Interleaved constants, local copies of helper parameters,
and fixed integer loop bounds brought it to 174. Checked forward
declarations brought it to 178 and event inputs to 184. Read-only global
aliases brought it to 193. Fixed-size matrices, scoped blocks and
grouped locals brought it to 201. Proven vector indexing in fixed loops
brought it to 203. Bounded local palette tables brought it to 205.
Constant global palettes brought it to 206. The fixed blur and glow
companions brought it to 214. The feedback-neighbour and geometry profiles
brought it to 218. The Light Leak companion and checked helper parameter
shadowing brought it to 225. Checked early exits from fixed loops
brought it to 230. Read-only legacy pixel rectangles for declared image
bindings brought it to 232. Checked control-sized targets and the legacy
persistence flag brought it to 234. Legacy desktop statements bring it to
239. Named-pass snapshots brought it to 243. Checked legacy helper names bring it
to 256. Bounded legacy headers brought it to 263. Checked scoped
value bindings brought it to 267. A pinned `DATE` clock brings it to
268. Checked integer control bounds brought it to 269. Value parameters
that shadow read-only aliases brought it to 270. Function-local scratch
tables and legacy counted loops brought it to 271. Checked precision hints
on numeric helper signatures brought it to 272. Checked vector helper
overloads brought it to 274. Bounded float distance sentinels bring it to
275. Exhaustive choice chains in `main` (direct equality to decimal
integers from a declared `long` `VALUES` set) brought it to 277. Checked choice-dispatch helpers bring it to
280. Checked per-draw budgeting for braced top-level `PASSINDEX`
chains brings it to 281. Inlining exact normalised-coordinate forwarding helpers brings it to
282. Checked small float-radius loops bring it to 283. Checked non-running initializers bring it to 284. Literal RGB palettes and checked lookup lowering bring it to
285. Counted integer choice proofs bring it to 287. Explicit bindings for unusable float defaults bring it to 289. Checked repeated products bring it to 290. Checked scalar and sampling overloads bring it to 291. Checked float records bring it to 292. Accounting for uniforms separately from texture slots brings it to 294. Checked floating-point final passes bring it to 295. Checked discarded image samples bring it to 296. Reviewed Neon compatibility brings it to 297. Checked compare/exchange networks and 3×3 gathers bring it to **298 of 327**, including 44 persistent shaders. Color Scales stores its
13 groups of 12 swatches in a generated immutable table. The conversion
requires an exact rectangular sequence of integer equality branches, one
literal RGB swatch per cell and a zero fallback; indices are checked and
clamped. Literal RGB constants still pay the source-token budget. Ordinary
typed constants and other branch patterns retain their existing rules. Glitch Displace has three scalar results
from pure helpers that are never read. Such single declarations in a
helper body move into an `if (false)` block: their expressions and types
are still checked, but they do not spend the per-draw work budget. A bounded manual float with integral
metadata endpoints can limit a unit-step float loop. A lexically stable
`float(int(radius))` copy also supports a symmetric walk through zero.
An exact top-level equality with zero may establish assignment to outer
values only when the loop demonstrably visits zero with no early exits;
a nonzero arm can inherit that assignment only when zero is the first
sample. The 16-trip limit and per-draw work caps are unchanged. This admits
the original Motion Mask; transient texture reuse also allows the original
full-size pass layout at 1080p without changing its frames. Only a single checked
`vec4 helper(vec2 uv)` returning `IMG_NORM_PIXEL(startImage, uv)` or the
corresponding `endImage` read is inlined. The argument is still evaluated
once, each sample still counts, and altered coordinates, additional work,
prototypes and overloads keep their normal costs. Linear Blur fits the
unchanged per-draw work limits through this lowering.
The driver evaluates the same draw-uniform selector for all fragments, so
conditions are summed and only the heaviest arm is charged per draw.
Each arm is still checked. Ordinary draws retain the 256-step, 384-call and
8192-expression-token limits, with separate whole-source caps. A recognised
host-pass arm on a named target with a literal raster of one or two pixels
can scan up to 256 fixed integer iterations. Those arms are metered separately
and share a pixel-weighted work budget. A screen pass, a computed size, or a
pixel-dependent selector cannot use this allowance.
All other branches (including selectors depending on pixel data) retain
the conservative summed cost. This admits the reviewed six-pass Auto Levels
with its pinned vertex companion. The checker proves no implicit fallthrough when every
choice is covered; each arm still pays the full budget and must initialise
any values it leaves live. Unchanged v002 Technicolor and v002 CRT Mask
use the main-body path. Shape Morph Wrap, Shape Morph Feedback Mask and
Audio Waveform Shape use the helper path. When a whole helper is a returning
choice chain, every call must pass an allowed decimal literal or an immutable
manual integer control whose declared choices fit the chain. The final case
is then emitted as an unconditional fallback for desktop GLSL; argument
ranges, work charges and every original arm are still checked.
The unchanged upstream
Worley Cells shader uses `1e10` to seed its two nearest-distance values.
ISF expressions accept decimal-point or exponent float literals up to
`1e10` in magnitude; the integer, loop, index, alias and GL Transition
limits are unchanged. Spectral Stained Glass uses the same bounded
cell technique in the bundled audio bank, with stereo FFT lighting.
Inside a checked integer loop, an equality chain covering every possible
counter value can establish that a local is assigned on each iteration.
An exit-free body can also prove cumulative assignments to outer locals:
direct, distinct counter cases must be visited in the guaranteed span, even
at the smallest allowed bound. Those writes do not make a value readable
earlier in the loop. Missing cases, conditional nesting, and early exits do
not establish these guarantees. No authored arithmetic, branches or work
bounds change. This admits Chroma Desaturation Mask and Color Replacement;
Three-Ink Register demonstrates both proofs in the footage gallery.

Reviewed desktop fragments can use one-argument macros whose entire body
is the parameter multiplied by itself two or three times. Expansion preserves
the original token order and precedence, including any authored parentheses.
Every copy counts against the normal source and work budgets. Other
function macros, conditionals outside the fixed desktop forms, and includes
remain unsupported. Mosaic uses this route, and Copper Mosaic demonstrates
it in the native transition gallery.

Checked scalar overload families can return `float` from distinct scalar
or vector input types. A sampling family can have an earlier
`float(vec2, float)` definition plus colour variants that multiply the
unchanged colour by an exact forward to that scalar function. The argument
to the forward must reduce the original colour through an already-declared
float-returning helper, and the RGBA form emits opaque alpha. Other same-family
calls, recursion, overload prototypes and overloads of renamed legacy builtins
remain unsupported. All variants are checked and ordinary calls
still pay the heaviest implementation. The original Dither-Bayer uses this
form; Neon Newsprint demonstrates it in the footage gallery.

Checked desktop shaders can use named file-scope records of up to four
scalar float fields. Local records, by-value helpers and complete
constructors keep their native GLSL types. The checker tracks each field
through every branch: one written field can be read, but passing, returning
or copying the full record requires all fields to be set. Arrays of records,
shared record storage, nested types and field subscripts remain unsupported.
Hexagonalize uses this feature for its hexagon coordinates; Honeycomb Glass
shows it in the transition gallery.

Chroma Mask and Multi Gradient use more than 16 inputs, but most are
ordinary uniforms. The catalogue and render evidence expose their
`input_counts` and the total `sampler_slots` so the distinction is visible.
Prism Foundry shows 20 value controls and one sampled image. The existing
pin checks, texture dimensions, per-draw work budgets and pass slot limits
are unchanged.

An explicit floating-point unnamed final pass preserves the shader's
extended-range values until the final output conversion. RE RGB Gradient
Generator uses this form; Sunburst Print demonstrates it in the footage
gallery. It does not add an HDR delivery format, a named feedback texture,
or a sampler slot to the authored shader.

A legacy standalone sample such as `IMG_NORM_PIXEL(inputImage, uv).r;`
may discard its result. The host verifies the sampler binding, arguments and
optional vector component selection, and still charges the normal work and
tracks its texture reads. It does not convert the expression to an assignment
or discard required image bindings. VHS Glitch uses this pattern, and Tape
Bloom demonstrates it in the footage gallery.

Neon uses a locally declared integer sample count in its ray loop; the
checker admits a literal-initialised count only when it is never rewritten.
It pays the existing bound of at most 32 counted steps and the regular
expanded work limits. The exact Neon companion is pinned to the existing
clamped-neighbours profile. The header reader ignores one blank duplicate
top-level description when there is exactly one populated description.
Other duplicate fields, nested duplicates and conflicting descriptions
remain errors. Afterdark Rays uses a checked 24-step sample loop.

The Median filter's legacy macros are finite compare/exchange sequences.
FrameRudiments accepts that one assignment template and compositions of
earlier checked templates. Calls must be complete statements with distinct
local variables or literal array cells. The exact row-major 3×3 gather
expands to nine checked image reads in order, proving all nine cells were
written before the network uses them. General statement macros and
arbitrary dynamic array writes remain unsupported. Silver Median uses the
same machinery for a median-of-medians comparison in the footage gallery.

At 1920 × 1080, 298 match the checked subset. The catalogue reports planned sizes and estimated
working texture bytes, not a memory cutoff. Drivers can still fail to
allocate large pass layouts. Run
`python -m framerudiments.isf_catalogue /path/to/ISF-Files/ISF` to reproduce.
Add `--size 1920 1080` to check pass sizes and the colour-buffer budget at
another output size. The static check cannot know the dimensions of bound
images, whose memory is accounted for when the project opens.
Reviewed local copies of Color Test Grid, RGBtoHSV and Wipe Right also
passed known-pixel checks on Mesa. The same goes for Deinterlace, Graph Paper
and Long Exposure; the latter also passed a cold seek and repeat check.
The unchanged Stereo Viewer matched a parameter-renamed reference over
30 frames, including its source endpoints; cold seeks and repeats matched.
The unchanged RGB Halftone Lookaround matched a scoped reference across
30 footage frames and reproduced exact seeks and repeat frames.
Unchanged TV Static matched the precision-free desktop reference for
30 transition frames, with exact repeat and seek frames. Unchanged Bad TV
and Luminance Melt also matched their non-overloaded desktop references
over 30 frames each, with exact repeats and seeks.
The collection is not bundled; static
admission does not verify every shader's driver behaviour or output size.
Shader files are
limited to 64 KiB; the screen target is capped at a 2048-pixel side and 2,097,152
pixels. Output colour and alpha read back from GL to the ordinary compositor.
Use separate renders for other GL effects; this feature does not qualify
cross-driver pixel parity. Native layer-cache reuse is disabled for ISF pixels.

The ISF demo renders on Mesa. Tests check causal waveform and FFT packing,
exact pass order and RGBA float feedback, round trips across actual feedback
checkpoints and excerpt repeats, and unchanged audio in the gallery.

For two-image radial reductions, the checked CrossZoom loop shape can emit
41 ordered taps with literal float counters. Generic fixed and dynamic loop
checks are unchanged; all expanded samples and arithmetic are still metered.

### Packed bitmap glyphs

The checked 8×16 bitmap decoder accepts a 96-entry table of four hexadecimal
words per glyph. Its generated GLSL bounds the lookup before converting the
index and uses unsigned masks and shifts only inside that fixed decoder. The
legacy row ordering is preserved. The rest of the source is checked normally;
this does not add general unsigned GLSL, bitwise operators or dynamic array
indexing. Glyph Telemetry demonstrates the decoder with original symbols,
a rolling scan and colour driven by the source waveform.

The packed calendar profile also admits the legacy Tiny Date Time Overlay.
It preserves the original 12/24-hour and placement choices, including the
blank leading column in 24-hour mode. The day and time come from the pinned
`date_start_utc` on the source clock. Only the verified local modulo reads
and digit formulas are specialized; arbitrary unsigned arithmetic remains
unsupported.

### Four-way Truchet tiles

The checked Truchet profile preserves the four diagonal orientations and
uses an explicit descending cubic edge in place of reversed `smoothstep`
arguments. Normal tile sizes are unchanged. At sizes so close to zero that
ordinary binary32 coordinate arithmetic risks overflow, it uses the original
zero-size branch. A non-finite noise value cannot leave a distance unassigned.
Tile Current demonstrates the same edge treatment with spectrum-driven ink.

### Persistent radial spectrum

Spectral Beacon stores the beam heading in one floating-point pixel and the
FFT history in a second, full-size floating-point surface. Both replay on the
source clock. A top-level `PASSINDEX` arm may return immediately after a full
colour write; the checker makes the remaining statements that arm’s exclusive
alternative. Nested, partial-output and other early returns still fail closed.

The exact upstream *Radial Spectrogram* file has an inverted `size` range
(`MIN: 1`, `MAX: 0.05`). The catalogue preserves that information. The
reviewed compatibility profile requires explicit `isf_audio.controls.size`
from 0 to 0.05 radians, for example 0.026. It does not adopt the contradictory
header’s default, swap the bounds, or repair other shaders’ metadata.

### Persistent circle trails

Neon Breadcrumbs records a moving point in a one-row persistent buffer and
paints the newest circle that contains each fragment. The Circle Trails
profile preserves the original first-positive-hit order and age colouring,
while sharing a single distance calculation and merging equivalent exits.
It can inspect all 32 positions within the ordinary full-size budget. With
one saved point, it reads that texel directly instead of dividing by zero.

### Reviewed exact-source desktop compatibility

The catalogue recognises all 327 files at the pinned VIDVOX revision
`395072d48b3ce7351ccb20a5fda54470591324df`: 308 guarded matches and 19
reviewed profile matches. The latter are separate from the structural subset.
These profiles select only exact fragment bytes, not a filename, and still
require the project's explicit trust and SHA-256 pin. City Lights also requires
the exact companion vertex pin. Any changed source goes back through the
ordinary guard; an unfamiliar shader cannot select a reviewed profile.

The compatibility layer keeps the author's ISF file untouched. It defines
otherwise undefined paths where necessary, such as a transparent result outside
a circle, a zero-initialized blur sum, or neutral hash input after overflow.
Some of the reviewed shaders do more work than the ordinary subset allows.
They retain their reviewed loop bounds and existing renderer allocation limits;
none increases the limits for arbitrary shaders or adds a texture-memory cap.

Run the [reviewed gallery](https://kieransimkin.github.io/FrameRudiments/isf-legacy/)
qualification with a local checkout of the pinned VIDVOX revision:

```sh
python integration/qualify_isf_legacy.py --upstream /path/to/ISF-Files/ISF --output ./reviewed-isf
```

The catalogue labels this path `reviewed-profile-match` and includes the identity,
maximum visits per loop and adaptation notes. Gallery qualification also checks
real desktop GL rendering and exact cold seeks. It does not redistribute
the upstream shader files in the website.
