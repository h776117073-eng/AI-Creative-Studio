# Pip & Pals local Colab GPU generation

The production task `tasks/pip_pals_local_gpu_video.py` downloads and runs Stable Video Diffusion XT weights inside the attached Colab GPU runtime. It does not use Vertex AI, Omni, API generation, or Google Drive. It generates eight image-conditioned shots from the approved character sheet, assembles a portrait MP4, samples frames for automated visual QA, and pushes the output folder back to this branch.

Dispatch `.github/workflows/colab_on_demand.yml` with `script_path=tasks/pip_pals_local_gpu_video.py`, `accelerator=T4` (or L4/A100 if assigned), and `timeout_seconds=7200`. The model repository may require Hugging Face access approval; if blocked, the script records the exact failure and commits its diagnostic report. The model is image-conditioned rather than text-conditioned, so scene-specific prompt fidelity must be judged during visual review.
