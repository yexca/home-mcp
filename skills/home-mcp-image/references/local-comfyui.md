# Local images with ComfyUI

Read this when drawing with `local_image_generate`. It runs a ComfyUI workflow chosen in the gateway's settings, so there
is no provider to bill. It draws from text only: `image_edit` always uses the remote provider.

```sh
python scripts/hmcp.py generate out/room-01.png --local --prompt-file=room.txt --negative="text, watermark" --size=1216x832 --quality=standard --seed=12345
```

## Options

- **The checkpoint and workflow are fixed by the gateway.** A caller cannot pass a model, a workflow or a node. Ask the user
  which model it is: the prompt style depends on it (tags for many anime checkpoints, sentences for others).
- **Size.** There is no `auto`; `health` lists the sizes. Pick one close to what the checkpoint was trained on, about one
  megapixel for SDXL. The list also contains much larger sizes, where a checkpoint may repeat the subject.
- **Quality** is a preset of steps, CFG and sampler: `draft`, `standard` or `high` by default. Find the composition with
  `draft`, then draw it again at a higher quality. The same seed gives a related picture, not the same one.
- **Style does nothing by default.** The gateway accepts `anime`, `realistic` and `illustration`, but each needs a preset
  in the settings, and none is defined at first. The call succeeds either way. Describe the style in the prompt.
- **Format does nothing with ComfyUI's standard `SaveImage` node,** which always writes PNG. Name the file `.png`, and
  convert it afterwards if the user needs another format.
- **Seed.** Without one the gateway picks one. The script records it in `<out>.json`, so a good picture can be repeated.
- **Limits.** It shares the one-job-at-a-time limit with the remote image tools, but has its own quota counter.

## Failures

The last row is returned at once; the others appear in the job's `error_code` and `error_message`.

| Message | Cause |
| --- | --- |
| `ComfyUI is unavailable` | ComfyUI is not running, or the gateway cannot reach its address |
| `ComfyUI rejected the request` | The workflow is not valid in this ComfyUI: a missing custom node, or a model file with another name |
| `ComfyUI workflow execution failed` | It started and then failed, often for lack of video memory. Try a smaller size |
| `ComfyUI generation timed out` | Slower than the gateway's wait limit. ComfyUI may still be drawing it, so a retry waits behind it |
| `local image workflow template …`, `… node mapping is invalid` | The workflow file or the node mappings in the gateway's settings are wrong |

Only the user can fix these, in ComfyUI or in the gateway's settings. Tell them the message. ComfyUI's own window or log
says which node failed.

## For the gateway's owner: adding a style

In the WebUI, "Style presets (JSON)" of the local image module maps a style name to node inputs of the workflow. For
example, with node `10` a LoRA loader:

```json
{"anime": {"inputs": [{"node_id": "10", "field": "strength_model", "value": 0.8}]}}
```

The name must also be in "Allowed style values". A preset changes nodes that are already in the workflow; it cannot add one.
