# Footage sources (checked 2026-11-03)

Livestream IDs change often, so re-check each one before a capture session. "Signal visible" comes from stream thumbnails, so confirm it on the live video.
Record each capture in `data/raw/SOURCES.csv`. YouTube's Terms of Service prohibit downloading without permission: use recordings only for private academic research, don't redistribute them, and ask the channel owner where you can.

## Best first picks (fixed, elevated, signal head in view)

| # | Location | URL | Notes |
|---|---|---|---|
| 1 | Springboro, OH, SR-741 & SR-73 (city-run) | https://www.youtube.com/watch?v=2juLrCH5w9U | Signal head in the foreground, stop bars: **best for red-light tests** |
| 2 | Coldwater, MI, "4 Corners" (city-run) | https://www.youtube.com/watch?v=1H0iTzv2jiQ | Several signal heads and crosswalks |
| 3 | Fresno, CA, Friant & Shepherd | https://www.youtube.com/watch?v=sTF-6_xinUU | Signals on mast arms; the thumbnail has a graphic over it |
| 7 | Tokyo, Shinjuku Ōgādo | https://www.youtube.com/watch?v=6dp-bvQ7RWo | High oblique view, stop lines, buses; signal heads only partly visible |
| 9 | Kingston, Jamaica, Devon House | https://www.youtube.com/watch?v=BPNCPQ-UDZA | Signal head in frame |
| 10 | Kingston, Jamaica, Half Way Tree | https://www.youtube.com/watch?v=C71bNZ1coG4 | Dense minibus and route-taxi traffic, closest to Addis; signal unconfirmed |

## Other streams

| # | Location | URL | Notes |
|---|---|---|---|
| 4 | Lebanon, TN, city camera trailer | https://www.youtube.com/watch?v=DgJlC8WemnE | The trailer may move |
| 5 | Jackson Hole, WY, Town Square | https://www.youtube.com/watch?v=1EiC9bvVGnk | Signals small in frame; night and snow |
| 6 | Ashland, OR, N Main | https://www.youtube.com/watch?v=gu0Ow9UqaF0 | Fisheye view; turn and wrong-way tests |
| 8 | Tokyo, Shibuya Scramble | https://www.youtube.com/watch?v=5B4LmH4JbnY | Mostly pedestrians, news overlay: weak |
| 11 | Davao City, PH, F. Bangoy & Soliman | https://www.youtube.com/watch?v=yznpQlk0exE | Tricycles and motorbikes (stand-ins for Bajaj); low view |
| 12 | Melbourne intersection | https://www.youtube.com/watch?v=gEbrHdFRgpQ | Turning movements |
| 13 | Bucharest, Obor Square | https://www.youtube.com/watch?v=JFMkWMeI6N8 | Very high: stopping and wrong-way tests, no plates |
| 14 | Attard, Malta (SkylineWebcams) | https://www.skylinewebcams.com/en/webcam/malta/malta/traffic/traffic-cam3.html | Junction view |

## Video datasets (fixed cameras)

| Dataset | URL | Access |
|---|---|---|
| UA-DETRAC | https://zenodo.org/records/14030107 (mirror, 11.8 GB) | Research use |
| Street Scene (MERL) | https://www.merl.com/demos/video-anomaly-detection | Free for research; includes illegal turns |
| Vietnam red-light running | https://github.com/namnv78/RunningRedlight | 108 videos, 628 red-light events; **no licence stated, ask the author** |
| PhysicalAI Traffic Anomaly (NVIDIA) | https://huggingface.co/datasets/nvidia/PhysicalAI-Traffic-Anomaly-Reasoning | Annotations CC-BY-4.0; videos keep their source datasets' terms |
| AI City Challenge (2022–24) | Request form via aicitychallenge.org | Research only |
| BMD-45 (IISc, Bengaluru) | https://huggingface.co/datasets/iisc-aim/BMD-45 | CC BY 4.0; images, includes auto-rickshaws (good for fine-tuning the Bajaj class) |
| UVH-26 (IISc) | https://huggingface.co/datasets/iisc-aim/UVH-26 | CC BY 4.0, 1.8M boxes, Indian vehicle classes |
| MIO-TCD | https://tcd.miovision.com/challenge/dataset.html | CC BY-NC-SA 4.0 |

## Plate datasets

| Dataset | URL | Notes |
|---|---|---|
| Ethiopian plates (Roboflow, ALPNR) | https://universe.roboflow.com/alpnr/ethiopian-plate-nuber | About 253 images, the only Ethiopian set found; check the licence |
| CCPD | https://github.com/detectRecog/CCPD | About 300k images, MIT: pretrain the plate detector |
| Egyptian car plates (Kaggle) | https://www.kaggle.com/datasets/alyalsayed/egyptian-car-plates | MIT; non-Latin script with character boxes |
| License Plates US/EU (Roboflow) | https://public.roboflow.com/object-detection/license-plates-us-eu | Subset of Open Images |
| RodoSol-ALPR | https://github.com/raysonlaroca/rodosol-alpr-dataset | Licence agreement by email |

Ethiopian plate test set: photograph parked cars yourselves (no CCTV needed), blur faces, and keep the photos on local disk (SRS privacy rules).

## Capture

```bash
COOKIES_BROWSER=chrome tools/capture_stream.sh https://www.youtube.com/watch?v=2juLrCH5w9U springboro 30
```
Without browser cookies, YouTube often blocks yt-dlp with "Sign in to confirm you're not a bot".

## Plate-readable footage (searched 2026-11-03)

Public intersection webcams are too wide: at 1080p a plate is 15–25 px wide, and readable plates need about 80 px or more. At 1080p, 80 px on a 30 cm plate means the frame can cover at most about 7 m of road.

| Source | URL | What it is | Access |
|---|---|---|---|
| AGH Parking Database | https://qoe.agh.edu.pl/parking-database/ | 22 parking-camera videos with plate text and plate corners (Poland) | Free for research, direct download |
| LSV-LP | https://github.com/Forest-Art/LSV-LP | 1,402 videos with 364k annotated plates (China) | Academic; BaiduYun (password fp52) or Dropbox |
| UFPR-ALPR | https://github.com/raysonlaroca/ufpr-alpr-dataset | 150 vehicles in 1080p sequences (Brazil) | Academic, signed licence (email) |
| UFPR-SR-Plates | https://valfride.github.io/nascimento2025toward/ | 10k tracks with near and far frames from a fixed roadside camera | Check terms |
| Pexels: toll plaza | https://www.pexels.com/video/driving-through-toll-plaza-on-sunny-day-34672583/ | 54 s, portrait | Pexels licence (free, no attribution) |
| Pexels: toll booth | https://www.pexels.com/video/hyundai-car-at-highway-toll-booth-29459826/ | 6 s | Pexels licence |
| Pexels: cars at a red light, night | https://www.pexels.com/video/cars-waiting-at-the-traffic-lights-at-night-10727425/ | 17 s | Pexels licence |
| Pexels: red light and bus | https://www.pexels.com/video/city-street-traffic-with-red-light-signal-32913728/ | 16 s | Pexels licence |

No open dataset combines a signal view with a plate camera. Self-filmed footage is the only source that gives a stop line, a signal and readable plates together.
