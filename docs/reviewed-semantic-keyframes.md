# Reviewed independent child scene chains

`python -m framerudiments.semantic_keyframes --root ROOT.png --registration DIR
--registration NEXT_DIR --output-size 1920 1080 --bpm BPM` opens the exact source
and ordered RasterMoves independent-child registration workspaces. Include BPM
when verified; the existing fast camera uses beat-first timing, with explicit
clock overrides supported through the shared compositor API.

`open_reviewed_child_chain(root_path, workspaces)` validates full-native geometry,
immediate parent pixels, exact registration and visual reviews, native receipt
status, full support and hard motion pass. It rejects working-only or held
candidates and changed hashes. Each accepted child must supply the exact
unblended nominal crop from its registered full field. Uses the existing
full-viewport registered compositor, two-layer disk cache and 2x supersampling;
no pasted patches, independent opacity animation or invented border coverage.

The command prepares a model-free camera proof, not a declaration of native
semantic quality. Caller supplies creative prompts and reviewed actual child
scenes. Where macro structure cannot register, obtain and review real intermediate
keyframes before attempting a transition.
