# 3D Rigged Character Output (`character_3d_rigged`)

- **Generated UTC:** 2026-12-08T01:21:08.302550+00:00
- **GPU:** Tesla T4 (14.56 GB VRAM)
- **Image-to-3D Model:** stabilityai/TripoSR (mc_resolution=256, baked 1024px texture)
- **Auto-Rigging Model:** Motius SMPL22 Template Auto-Rigger (capsules skinning)
- **Vertices / Bones:** 145688 vertices, 22 bones
- **Skin Weight Coverage:** 100.0%
- **Deformation Smoke Test:** passed (delta=0.00085)

## Directory Structure
- `input/` — Original A-Pose image & clean RGBA cutout
- `raw_mesh/` — Unrigged 3D mesh (`.obj`, `.glb`) and albedo texture (`texture.png`)
- `rigged/` — Rigged character (`.glb`, `.fbx`, `.blend`) and `rig_qa_report.json`
- `previews/` — Front, side, back, and wireframe rig preview renders
