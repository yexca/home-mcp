# Local images with ComfyUI

Read this when drawing with `local_image_generate`. It runs a ComfyUI workflow chosen in the gateway's settings, so there
is no provider to bill. It draws from text only: `image_edit` always uses the remote provider.

```sh
python scripts/hmcp.py generate out/room-01.png --local --prompt-file=room.txt --negative="text, watermark" \
  --size=1216x832 --quality=standard --seed=12345
```

- **The checkpoint and workflow are fixed by the gateway.** A caller cannot pass a model, a workflow or a node. Ask the user
  which model it is: the prompt style depends on it (tags for many anime checkpoints, sentences for others).
- **Size.** There is no `auto`; `health` lists the sizes. Pick one close to what the checkpoint was trained on, about one
  megapixel for SDXL. The list also contains much larger sizes, where a checkpoint may repeat the subject.
- **Quality** is a preset of steps, CFG and sampler: `draft`, `standard` or `high` by default. Find the composition with
  `draft`, then draw it again at a higher quality. The same seed gives a related picture, not the same one.
- **Style** changes nothing unless the gateway has a preset for that name ("Style presets" in the local image settings, empty
  by default). Describe the style in the prompt.
- **Seed.** Without one the gateway picks one. The script records it in `<out>.json`, so a good picture can be repeated.
- **Limits.** It shares the one-job-at-a-time limit with the remote image tools, but has its own quota counter.
- **`PROVIDER_UNAVAILABLE`** usually means that ComfyUI is not running, or that the workflow file is missing. Tell the user.
