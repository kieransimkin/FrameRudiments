# Installed Filmora effect and transition coverage

The Filmora project importer now has a read-only installed-resource inventory
and a native-comparison graph entry point. It keeps several distinct evidence
levels rather than claiming that similar effect names prove identical output:

- installed built-in, downloaded render payload, downloaded metadata, or
  cached online listing;
- an existing WFP comparison registration, a conservative built-in identity
  comparison, a native visual/audio comparison only, or an unmapped item;
- a separate pinned-asset/mask requirement;
- per-project and per-reference-render output parity, which remains unverified
  until actual Filmora exports have been compared.

Run the audit on the computer that has Filmora installed, selecting the actual
versioned application directory and its roaming profile:

```powershell
uv run framerudiments-import audit-filmora-catalog `
  --install-root "$env:LOCALAPPDATA\Wondershare\Wondershare Filmora\15.7.20.21613" `
  --profile-root "$env:APPDATA\Wondershare\Wondershare Filmora" `
  --output filmora-catalog.json
```

The SQLite connection is read-only and only reads public resource catalogue
columns, not custom/user/account records, resource download URLs or credentials.
Resource identity is deduplicated by type and numeric ID; conflicting identity
is explicitly recorded. No vendor shaders, binaries, media or remotely listed
effects are downloaded, copied or executed. Built-in descriptor fingerprints
are from small configuration metadata only. The catalogue covers the local
application's observed resource directories and its cached provider listings,
not an assertion that every listing is currently licensed or available.

To generate an ordinary native effect graph for a registered comparison:

```powershell
uv run framerudiments-import filmora-catalog-graph filmora-catalog.json `
  --entry resource:2:1668922 --progress 0.5
uv run framerudiments-import filmora-catalog-graph filmora-catalog.json `
  --entry builtin:video-effect:Cartoon
uv run framerudiments-import filmora-catalog-graph filmora-catalog.json `
  --entry builtin:audio-effect:echo
```

The result is an existing EffectGraph or AudioEffectGraph specification, not a
separate renderer. The native timeline and effect-graph clocks and beat timing
remain authoritative. Optical combinations are ordered DAG connections. Audio
uses only existing audio-DAG primitives with explicit native comparison defaults.
Presets requiring particular original LUTs, matte assets or sound resources are
not silently replaced with arbitrary files.

## First observed installation coverage

The inspected Filmora 15.7.20.21613 installation returned 11,892 distinct local
built-in and resource-catalogue entries (including non-effect resource types),
with 48 downloaded standard transitions and 21 built-in video transition
directories. All 48 downloaded standard transitions have a native comparison
or an existing pinned-asset route; nineteen built-in transitions have native
comparisons. MaskBlend requires an explicit mask graph rather than a two-input
transition; fade2 and the AI Smooth Transition remain open pending source
evidence. The downloaded Glitch SFX resource uses its existing original-audio
binding. Nine built-in transitions additionally admit the existing optical
comparison WFP profile when their installed GUID, catalogue ID/slug, standard
metadata, flags and controls all agree. This is not an observed instance or
vendor-kernel parity claim.

The same catalogue now routes the independently implemented Boris/NewBlue
visual comparison families, 87 built-in video effect families/variants,
and 18 built-in audio presets into already existing native nodes. Actual
coverage counts can be regenerated on the installed application, and differences
between version snapshots should remain visible rather than silently changing
a candidate. Expand the registered maps with reviewed installed metadata and
reference tests; only add a new native primitive when none of the existing
effect graph, optics, audio graph, segmentation or asset-binding infrastructure
can express the desired operation.
