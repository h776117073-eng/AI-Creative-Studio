# TALA 3D — Revision 32 Work Log

**Project:** [TALA COFFEE — Cinematic 30s Commercial Scene](https://higgsfield.ai/3d-jutsu/79346d82-7168-453e-8789-c0d16d1c5b06)  
**Latest committed scene revision:** 33 (Revision 32 lookdev remains the preceding milestone)  
**Blender runtime:** Blender 5.2 worker  
**Reference workspace:** [Interactive Blender sculpt studio notebook](https://colab.research.google.com/github/h776117073-eng/AI-Creative-Studio/blob/main/notebooks/TALA_INTERACTIVE_BLENDER_SCULPT_STUDIO.ipynb)

## Revision 28 — hands

- Refined the cross-section proportions of ten finger meshes while preserving the existing 58-bone rig.
- Added ten curved fingernail plates in a single mesh (700 vertices, 680 faces), each weighted to its corresponding distal finger bone.
- Added a warm rose porcelain nail material.
- Geometry checks found no pairwise finger intersections. The resting fingers intentionally contact the palm; the cup-hand fingers remain separated from the palm mesh while gripping the cup.
- Published close-up QA renders for both hands.

## Revision 29 — eyelids and blinking

- Added left and right upper eyelid quad surfaces (225 vertices and 192 faces each).
- Added a full-closure corrective shape key to each eyelid.
- Connected each blink shape key to the existing lid.L / lid.R bone rotation drivers.
- Driver tests at frames 32, 120 and 680 returned full closure on both eyes; open-state tests returned zero.

## Revision 30–31 — mouth and expression

- Added smile-corner lift shape keys to the upper and lower lips.
- Added lip-separation shape keys driven by the jaw control.
- Added cheek-lift shape keys driven by the mouth expression control.
- Added a dark mouth-cavity mesh for depth during speech.
- Added a controlled smile beat to the existing 30-second performance.
- Visual QA identified dark leakage at the smile corners. Revision 31 added a driven cavity-width corrective shape key. The follow-up render showed the corners closed without background gaps.

## Revision 32 — material look development

Updated the existing skin, hair, shirt, jogger, sneaker and lip materials:
- Skin: refined subsurface scattering, coat and subtle micro-relief.
- Hair: adjusted roughness, anisotropy and subtle surface variation.
- Shirt and joggers: added low-amplitude procedural fabric relief.
- Sneakers: refined leather roughness and coat.

## Revision 32 artifacts

The committed 3D Jutsu revision contains:
- Editable Blender scene: **13,454,518 bytes**
- GLB export: **10,537,596 bytes**
- Scene revision: **32**

Open the committed scene and retrieve its current exports from the project page:
https://higgsfield.ai/3d-jutsu/79346d82-7168-453e-8789-c0d16d1c5b06

The .blend and .glb are committed in the 3D Jutsu project. This GitHub branch currently stores this work log and the reproducible Colab workspace, not copies of the binary exports.

## Remaining work — not yet approved as final

This is a refinement pass, not a final Disney/Pixar-level character approval. The existing character still needs a deeper modeling and topology pass:
1. Compare head, eye spacing, cheek width, jaw, nose and mouth against the four approved TALA reference sheets.
2. Rebuild the torso, shoulder, waist, pelvis and leg transitions as coherent organic forms rather than relying on separate primitive-like body pieces.
3. Improve hand-to-palm continuity and validate the cup grip from front, side and three-quarter views.
4. Refine hair masses, bun silhouette, strand flow and hair-to-collar clearance.
5. Rebuild clothing thickness, folds and contact surfaces.
6. Perform deformation tests across the full animation range, then retopology and final export QA.

Do not describe the character as final or fully reference-matched until those stages have been completed and visually verified.


## Additional QA — geometry and deformation

- Evaluated the full TALA mesh bounds at frame 1: 1.6999 m tall, 1.0645 m wide and 0.6409 m deep.
- Confirmed the existing rig has four IK constraints: left/right hands and left/right feet.
- Rechecked all ten nail plates against their matching finger meshes over frames 1, 32, 80, 120, 160, 200, 320, 480, 560, 680 and 720.
- Nail-to-finger surface gaps stayed approximately 0.04–2.21 mm on the eight fingers, 0.01–2.61 mm on the cup-hand thumb, and 0.06–5.79 mm on the resting-hand thumb. The resting thumb needs a closer fit pass.
- The 1.6999 m overall height is confirmed, but the reference proportion audit is still open. Head/hair scale, torso-to-leg balance and silhouette must be compared directly against the approved front/side/back sheets before changing proportions.



## Revision 33 — resting-thumb nail fit

- Found a 5.79 mm maximum gap on the resting-hand thumb nail plate.
- Applied a local surface-conform correction to 59 vertices, preserving the distal thumb bone binding and the rest of the nail mesh.
- Re-ran the 11-frame test (frames 1, 32, 80, 120, 160, 200, 320, 480, 560, 680 and 720).
- Resting-thumb maximum gap is now 0.75 mm; the maximum across all ten nails and all tested frames is 2.61 mm.
- This is a geometric proximity check, not a substitute for final rendered close-up review.
