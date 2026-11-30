# Tala Coffee AI Art QR — Final Delivery

**Status: generated and verified on Google Colab T4.**

- Target URL: https://tala-coffee-menu.vercel.app/
- Final image: [TALA_COFFEE_AI_ART_QR_2400px.png](./TALA_COFFEE_AI_ART_QR_2400px.png)
- Scan report: [FINAL_SCAN_REPORT.json](./FINAL_SCAN_REPORT.json)
- Complete package: [TALA_COFFEE_AI_ART_QR_DELIVERY.zip](./TALA_COFFEE_AI_ART_QR_DELIVERY.zip)
- Candidate report: [candidate_scan_report.json](./candidate_scan_report.json)

## Verification

The final 2400×2400 PNG passed decoding at 480, 600, 900, 1200, and 1600 pixels. Each tested size decoded the exact target URL using OpenCV; ZBar also decoded the 480px and 1600px samples. This is a software decoder test, not a substitute for testing the printed QR with several real phone cameras.

## Generation

- Runtime: Google Colab, Tesla T4
- ControlNet: monster-labs/control_v1p_sd15_qrcode_monster (v2)
- Base model: Lykon/dreamshaper-7
- Selected candidate: scale 1.40, seed 17
- QR contrast repair on the selected artwork: 0.46
- Final 2400px enlargement: nearest-neighbor to preserve module edges
- Final-size additional repair: 0.00 (the already repaired artwork passed after enlargement)

The image and reports were uploaded by the notebook to this repository after all cells completed successfully.
