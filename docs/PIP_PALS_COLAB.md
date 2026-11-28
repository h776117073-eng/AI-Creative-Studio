# Pip & Pals Playtime — Colab production path

This branch isolates the Farmyard Freeze Dance short from the repository default task. It uses the existing headless Google Colab CLI workflow, not Google Drive.

## Safety and model lock

- Only `veo-3.1-generate-001` on Google Cloud Vertex AI, region `us-central1`.
- Gemini Omni / Gemini Developer API generation is explicitly excluded.
- Colab accelerator is `none`: video generation executes on Google's hosted model service, so a Colab GPU is not required.
- The first task is a no-cost preflight. It does not create storage buckets or submit generation requests.
- No Drive mount is performed. Preflight report is committed under `runs/pip-pals/`.

## Assets

- `assets/pip_pals_character_reference.svg`: established Pip, Daisy and Pogo character model sheet.
- `prompts/pip_pals_scenes.json`: eight scene prompts and voiceover cues for a vertical 9:16 short.

## Dispatch

Run **Colab On Demand (headless)** via GitHub Actions on branch `feat/pip-pals-farmyard-colab-20261129`, setting `script_path=tasks/pip_pals_colab_preflight.py`, `accelerator=none`, and `timeout_seconds=900`. The repository requires `COLAB_CREDENTIALS` as a GitHub Actions secret for Colab CLI control-plane authentication.

## Vertex requirements for the generation phase

The Colab runtime must have Google Cloud ADC with `aiplatform.endpoints.predict` and suitable Cloud Storage permissions. Vertex AI API must be enabled in the project, and a GCS output bucket in `us-central1` must be supplied or provisioned by an authorized principal. The preflight records only credential class, project ID and readiness booleans; it never writes access tokens or secret content to logs.
