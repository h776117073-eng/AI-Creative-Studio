# Tala Web 3D

Standalone browser-based 3D cafe scene built with Three.js. This page loads the existing rigged Tala character model from `outputs/character_3d_rigged/rigged/character_rigged.glb` and constructs the cafe environment procedurally in JavaScript.

## Run locally

From this directory:

```bash
python -m http.server 8080
```

Open `http://localhost:8080`. An internet connection is required for the Three.js modules and the GLB asset hosted in the public GitHub repository.

## Controls

- Drag to orbit the camera.
- Mouse wheel or pinch to zoom.
- Use **إعادة العرض** to reset the camera.
- Use **إيقاف الحركة** to pause camera rotation and character motion.

The scene is an isolated addition. It does not change the existing film pipeline, Blender files, or source character assets.
