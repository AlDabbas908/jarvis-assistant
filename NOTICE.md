# What Jarvis is made with

Jarvis's own code and drawings are under the GNU General Public License, version 3 or later (see LICENSE). These parts are
other people's.

## In this repository

| What | By | Licence |
|---|---|---|
| Saira, the display's font | The Saira Project Authors | SIL Open Font License 1.1, `jarvis/hud/static/saira-LICENSE.txt` |
| Manufacturing Consent and Newsreader, the newspaper's fonts | Their project authors | SIL Open Font License 1.1, `jarvis/newsprint/LICENSE-fonts.txt` |
| Coasts, borders and roads on the globe and the map of a mission, where there is one | Natural Earth | Public domain |
| Places on the globe and that map, where there is one | GeoNames, geonames.org | CC BY 4.0. Cut down and rounded |
| Stars and constellations, where there are any | Hipparcos catalogue, by way of d3-celestial, (c) 2015 Olaf Frohn | BSD 3-Clause, beside the file |

## Fetched when you install or first use him, and not in this repository

| What | Licence |
|---|---|
| Kokoro-82M, his voice | Apache 2.0 |
| kokoro-onnx | MIT |
| ZONOS3-Mini, for a voice you record | Apache 2.0 |
| llama.cpp, which runs it | MIT |
| phonemizer and eSpeak NG, which say how words sound | GPL 3.0 or later |
| Piper, another voice | GPL 3.0 or later. Each voice has its own terms |
| openWakeWord | Apache 2.0 |
| openWakeWord's "hey jarvis" model | **CC BY-NC-SA 4.0: not for commercial use** |
| Whisper, by way of faster-whisper | MIT |
| His ears for "um" and "uh" (`jarvis/umms.npz`), trained by `tools/umms/train.py` on the AMI Meeting Corpus, groups.inf.ed.ac.uk/ami/corpus | The corpus is CC BY 4.0 |
| CED-tiny, which knows kinds of sound, for hearing the doorbell | Apache 2.0 |
| His ear for doorbells on top of it (`jarvis/doorbell.npz`), trained by `tools/doorbell/train.py` on recordings of FSD50K (Fonseca and others, zenodo.org/records/4060432), only those that are CC0 or CC BY. The list of them and who made each is in the dataset | The dataset is CC BY 4.0 |
| The model that listens for a name, k2-fsa's keyword zipformer | Apache 2.0 |
| Hand tracking models, from OpenCV's model zoo | Apache 2.0 |
| U²-Net, for removing photo backgrounds and for scanning things on this computer | Apache 2.0 |
| COLMAP (pycolmap), which finds where the phone was when you scan something | BSD 3-Clause |
| Manifold, which makes his designs and scans solid | Apache 2.0 |
| Cohere Transcribe 2 Nano, which hears languages other than English | Apache 2.0 |
| tiny-voca-neural, his voice in Arabic | Apache 2.0 |
| Piper's French voice "upmc" (Pierre and Jessica), made from recordings of UPMC, by way of MaryTTS | CC BY-SA 4.0 |
| Piper's German voices "thorsten" and "kerstin", and "davefx", "paola" and "faber" for Spanish, Italian and Portuguese | CC0 |
| CATT, which adds the vowels in Arabic | Apache 2.0 |
| The other Python packages in requirements.txt | Each its own: see its page on pypi.org |

## Shown while he runs

Pictures come from Wikipedia, Wikimedia Commons and Openverse with the name of who made them, news from each publisher's own
feed with a link, traffic from Mapbox, and addresses from OpenStreetMap (openstreetmap.org/copyright).
