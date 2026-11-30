# TALA COFFEE AI Art QR

Google Colab notebook for generating an artistic QR code for the public Tala Coffee menu using QR Monster ControlNet and the supplied Tala character image.

- Menu URL: https://tala-coffee-menu.vercel.app/
- Open notebook in Colab: https://colab.research.google.com/github/h776117073-eng/AI-Creative-Studio/blob/main/notebooks/TALA_COFFEE_AI_ART_QR_STUDIO.ipynb
- ControlNet: https://huggingface.co/monster-labs/control_v1p_sd15_qrcode_monster
- Base model: https://huggingface.co/Lykon/dreamshaper-7

The notebook prompts for the original Tala character image, generates multiple candidates, tests decoding at 480/600/900/1200/1600 pixels using OpenCV and ZBar, attempts increasing QR-contrast repair if necessary, and refuses to mark a final image complete unless all size checks decode the exact menu URL. It saves outputs to Google Drive and can optionally upload them to this repository using a GITHUB_TOKEN Colab Secret.

Runtime: Google Colab GPU (T4 recommended). Select Runtime > Change runtime type > T4 GPU before running.

Important: this notebook has been committed to the repository but has not been executed in a live Colab runtime from this ChatGPT session. A connected Colab browser session or authenticated Colab MCP runtime is required for remote execution. Do not treat the notebook commit as proof that image generation completed.
