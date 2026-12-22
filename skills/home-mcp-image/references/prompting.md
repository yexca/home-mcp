# Prompting through the gateway

Read this when writing prompts for `image_generate` or `image_edit`. The lessons come from about 30 illustrations of one
character, drawn in December 2026 with a GPT Image model. Other models may behave differently.

## Format and size

- **Size.** Leave the size at `auto` and write the ratio and orientation in the prompt ("a wide 16:9 landscape
  illustration"). `auto` then returned 1672×941 every time, about 0.87× of 1080p. Ask for an explicit size when the pixel
  count matters.
- **Check it.** Check the size and orientation of every image. A model may choose its own.

## Room for something laid over later

- **Reserve the area in words.** For a cover with a title: "she is in the RIGHT half, her face at about 62–68 % of the
  width and in the upper half. The LEFT 45 % is calm, dark, uncluttered space". Also name where the subject must not be:
  "keep her face and hands out of the bottom 15 % and out of the bottom-right corner" (platform badges).
- **No text.**

  > No text, no letters, no numbers, no logos, no watermark, no signature, no user-interface labels anywhere in the
  > picture; any screen shows only abstract shapes of light.

  Even so, look for shapes that read as a logo, such as a shadow on a laptop lid.
- **Leave out what must not appear,** by name: "No other characters, no books, no posters".

## Anatomy and held objects

Hands and props were the most common faults.

- **Extra hands.**
  - Two hands on one umbrella shaft grew a third hand in all four candidates.
  - Two hands raised to the cheeks made the model add a second umbrella that nobody held.
- **Ask for fewer hands in view.** "ONLY ONE HAND IS VISIBLE IN THE WHOLE PICTURE. Her right hand alone holds … Her left
  arm hangs straight down … her left hand is below the bottom edge and is not drawn." This fixed the third hand.
- **State the anatomy bluntly, early:**

  > ANATOMY IS THE PRIORITY: she has exactly two arms and exactly two hands, no more. Each visible hand is small, graceful
  > and correctly drawn with one thumb and four fingers, clearly attached to the end of its own sleeve and arm.

- **Describe a prop's structure as an engineer would:**

  > ONE open transparent umbrella with ONE straight shaft, running from the small knob at the exact centre of the canopy
  > straight down to ONE J-shaped hook handle … No second stick, no parallel rod, no detached or doubled handle.

- **Separate the objects that touch.** Long hair and the shaft kept crossing. Saying where the shaft runs ("through OPEN
  AIR beside her head, a clear gap away from her face and hair") and moving the hair ("on that side her long hair is swept
  back behind her shoulder") reduced it but did not remove it. Expect to choose among candidates.
- **A one-sentence self-check at the end** ("Check before finishing: exactly one hand …") did no harm. It is unclear
  whether it helped.

## Edit from a reference, or text only

- **`image_edit` with a design sheet** keeps the character's look. It also keeps the sheet's style and its poses, so a new
  pose fights the reference.
- **Text only (`image_generate`)** gave the cleanest anatomy and the most natural poses. The look stays close if the
  description is precise: hair, eyes, accessories, outfit and colours, item by item.
- **A mood line** changed the faces most, for example "a small, soft, shy smile, a calm serene face".
- **Change one thing per edit.** To vary only the expression of a finished candidate, upload that candidate and edit it.
  "Keep EVERYTHING exactly as it is … Change ONLY her facial expression to …" changed the face and kept the hands, the
  prop and the framing.
- **Redraws inherit faults.** An edit of a faulty picture keeps the fault. Give a reference that is right in the respect
  being fixed, or go text only.

## Looking at results

- **Full size, zoomed in.** Look at the hands, the held objects and the face of every candidate. Then look at it in its
  final use: a cover at feed size.
- **Number them and say why.** Never reuse a number. Note per candidate why it is or isn't usable, so that a later round
  doesn't pick a rejected one.
- **Let the user choose** among the clean ones. Four per prompt was enough to get one or two.
