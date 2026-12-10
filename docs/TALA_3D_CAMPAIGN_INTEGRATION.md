# TALA 3D — Campaign Integration and Production Acceptance

## Why this asset exists
The repository already contains the TALA Coffee QR/menu artwork, a vertical drink-art series, and short beverage-promotion videos. The QR artwork is a 2400 x 2400 master with a recorded scan-validation report covering 480, 600, 900, 1200, and 1600 pixel test sizes. Its destination is https://tala-coffee-menu.vercel.app/. The beverage artwork workflow produces a 27-item vertical 9:16 set, and the video workflow consumes a larger product-image set to create short promotional clips.

The 3D character is intended to become the recurring mascot that visually connects the menu, beverage artwork, and future campaign videos. It is not a replacement for those assets and should not be published as a campaign-ready character until identity, geometry, rigging, and exports pass review.

## Identity source of truth
Use `assets/tala_front_apose.jpg` as the single-image geometry source. It shows one full-body frontal A-pose with visible separation between the arms, torso, and legs, and the correct shirt wording, "COFFEE IS MY BFF". Use `assets/tala_character_references/tala_identity_reference.webp` only as a secondary identity reference. Never feed a contact sheet or a multi-character board into the single-image reconstruction step.

The character traits to preserve are the large brown eyes, brown hair in a messy bun with fringe, visible facial freckles, white slogan T-shirt, brown joggers, white sneakers, and wrist accessories. The original source artwork remains authoritative; generated 3D textures may approximate details that the single-view reconstruction cannot infer.

## Production and quality gates
1. Validate reference file integrity, decodeability, dimensions, and SHA-256 before model inference.
2. Use a CUDA runtime. Select the highest available accelerator tier (H100, A100, L4, then T4); only retry or fall back for explicit allocation/network failures. Do not silently downgrade to CPU.
3. Reconstruct from the single full-body A-pose reference, then inspect the fitted geometry. Require `pose_width_ratio >= 0.34` and `depth_height_ratio <= 0.75`; missing diagnostics or failed thresholds block publication.
4. Reject disconnected or degenerate geometry, multiple dominant body shells, implausible mesh connectivity, and incomplete rig weights.
5. Validate the SMPL22 body rig, bone hierarchy, skin-weight coverage, and a non-zero deformation smoke test.
6. Export GLB, FBX, and BLEND. Render front, side, and back previews. Verify files and QA reports before creating a draft GitHub release.
7. Keep visual identity approval pending until the previews have been compared with the source. A passing skeleton or export alone is not proof of likeness.

## Scope boundaries
The current SMPL22 setup is a body-motion/retargeting rig. It is not a detailed facial-expression rig, finger rig, cloth-simulation setup, or a final cinematic character pipeline. Close-up facial acting and hand-specific performance require a later rig-enhancement stage. A consolidated approved advertising script and shot list were not found in the repository, so no new scenes are assumed here.

## Storage and delivery
The canonical source, code, reports, previews, and draft release assets live in this GitHub repository. Google Drive is not part of this delivery path. Failed runs must retain a full task log and a machine-readable failure report; successful runs must publish the same logs alongside the candidate package.
