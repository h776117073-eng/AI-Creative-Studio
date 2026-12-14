# Tala AI Film - isolated Colab AnimateDiff pipeline

This is a separate production path on branch tala-ai-video-20261214. It does not overwrite the original Blender film release tala-film-v1.

## Source material
- Drive folder: محتويات الفيلم
- Tala character reference and café interior/exterior photographs are copied into assets/tala_ai/references/.
- Five scene anchors are extracted from the already-approved 20-second reference film.
- The second female character reference is preserved but intentionally not used in the Tala-only 20-second story.

## Model
- AnimateDiff Video-to-Video (guoyww/animatediff-motion-adapter-v1-5-2)
- SD 1.5 base (Lykon/dreamshaper-8)
- Optional IP-Adapter Plus SD1.5 for the Drive character/café reference sheet.
- Each shot starts from one approved image, repeated into a 16-frame conditioning clip, with a precise motion prompt.
- Output is 4 seconds per shot, interpolated to 24 fps and upscaled to 1920x1080.

## Session isolation
The workflow creates a fresh named Colab session using colab new with a unique session name and GPU. It never calls a global colab stop, never lists or reuses existing sessions, and only stops the exact session name created by this workflow after the render finishes.

## Scene order
1. Tala sits alone after closing and slowly lifts her head.
2. The golden coffee bean falls and lands on the table.
3. Tala reaches out and touches the bean.
4. Tala gently blows; golden steam forms a heart.
5. Tala stands, smiles, and the café warms; the real Arabic tagline is overlaid in post.

Each scene is downloaded, checked for duration, frame rate, resolution, decodable frames and brightness, then uploaded to the tala-ai-film-v1 GitHub release before the next scene begins.
