# Short reel visual planning experiment

Run on the render host in a new private job directory. Requires Python 3.12,
Pillow 13, NumPy, FFmpeg, ffprobe and local Ollama with qwen3-vl:4b installed.
Set CODE to the absolute path of scripts/vlm_edit. Place a licensed bold sans
font at sans.ttf and an italic serif at serif.otf. Use upright, constant 30 fps
video with AAC audio, a single speaker and a pre-approved cut. The experiment
keeps audio intact. It does not choose takes, source assets or transcribe.

Supply input.json with 1–16 ascending caption beats in seconds, starting at
zero, 1–8 approved local images and three grounded diagram labels. Example:

```json
{
  "beats": [
    {"start": 0, "text": "A new idea", "lines": ["A new", "idea"]},
    {"start": 2, "text": "reaches a customer", "lines": ["reaches a", "customer"]}
  ],
  "assets": {
    "parcel": {"path": "parcel.jpg", "anchor": 0.55, "top": true},
    "shop": {"path": "shop.png", "cutout": true, "width": 820}
  },
  "route": ["Idea", "Product", "Customer"]
}
```

The optional photo anchor controls horizontal cropping. Top moves captions
above the subject. Use transparent PNGs for cutouts. Treat configuration as
trusted local input. Do not pass user-controlled paths to these scripts.

```sh
python "$CODE/test_director.py"
python "$CODE/director.py" input.json base.mp4
python "$CODE/render.py" input.json base.mp4 draft.json
python "$CODE/director.py" input.json base.mp4 --review
python "$CODE/render.py" input.json base.mp4 final.json
```

The director sends sampled frames and candidate images to Ollama on loopback.
Review also includes draft frames. The model picks a visual treatment and
horizontal focus per beat. The renderer uses fixed timing and captions, with
no generated code execution. Inspect both plans and play both renders. A
single frame per beat cannot establish smooth motion or lip sync. Validate
the actual output before sharing. Use a fresh directory for each run because
reruns replace the corresponding plan and video.

To restrict cutaways, add a top-level tags object mapping each asset ID to
lowercase subject words, e.g. `"tags":{"parcel":["package","customer"]}`.
Only an exact token match admits a tagged asset. Untagged assets remain
available. The model chooses from the resulting shortlist per phrase.
Pacing rules return to the face after two inserts or on duplicate artwork.
Compare draft-raw.json and review-raw.json with draft.json and final.json to
see the model's original choices and the effect of those rules. The Qwen3-VL
prompt uses model-specific image tokens. Do not assume other model templates
will interpret those tokens.

## Optional hosted comparison

Only with permission to send the contact sheets, candidate art and transcript to
OpenRouter and its NVIDIA provider, set OPENROUTER_API_KEY privately for the
director process. Use a separate job folder and append
`--model nvidia/nemotron-3.5-super-vl:free` to both director invocations.
The review sends draft frames too. Keep credentials out of project files and
shell history. A missing key, unavailable free endpoint or invalid response
stops the run. No paid model fallback is configured. The rendering commands
are unchanged. Test both adapters without external requests by running
`python -m unittest discover -s "$CODE"`.
