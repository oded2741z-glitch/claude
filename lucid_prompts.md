# Lucid - Image & Video Prompts

## How to use

1. Generate the **base room** first (01_room_dark.jpg). Every other room image must keep the exact same camera, framing and furniture.
2. For every room variant, use your tool's **image edit / reference image / inpainting** mode with the base room as input, and change only the part described. Do not regenerate the whole room from scratch.
3. Size: same as the base room (2000x1125, 16:9), JPG. Videos: 1920x1080, MP4, 3-6 seconds unless noted.
4. Paste the STYLE block at the end of every prompt.
5. Keep the file names exactly as written - the code will load them by name.

## STYLE (add to every prompt)

```
Black and white photograph, heavy film grain, 1970s, realistic, cinematic horror, low-key moonlight, deep shadows, desaturated, slightly soft focus, no text, no watermark, 16:9.
```

## THE ROOM (repeat this description in every room prompt)

```
First-person view standing in the middle of a small old child's bedroom at night, looking at the back wall. On the left: a tall wooden wardrobe with two closed doors. Back wall, left side: a single wooden bed with a rumpled blanket and one pillow; next to it a small nightstand with a small lamp (off) and a digital alarm clock whose display is completely dark and blank. Back wall, center: a window with thin curtains, a streetlight glowing outside. Back wall, right side: a wooden door, and next to it an old round light switch on the wall. On the right wall: a tall standing mirror in a wooden frame, and a small empty wooden desk. Under the desk on the right: a deep dark shadow. A few wooden toy blocks on the floor in front of the bed.
```

> The clock display is blank on purpose: the game draws the time on top of it, so it can change. The notebook appears only in the close-up (checks/notebook_close.jpg).

---

## A. Base room states (awake and dream use the same base)

| File | Prompt (THE ROOM + this + STYLE) |
|---|---|
| `room/01_room_dark.jpg` | THE ROOM, lights off, lit only by moonlight and the streetlight through the window. |
| `room/02_room_light.jpg` | THE ROOM, same framing, the ceiling light is ON: warm even light, shadows soft, everything clearly visible. |
| `room/03_closet_open.jpg` | THE ROOM, the wardrobe doors are wide open, inside: hanging clothes and darkness at the back. |
| `room/04_closet_open_eyes.jpg` | THE ROOM, the wardrobe doors are open a crack, two glowing white eyes and a wide grin barely visible in the darkness inside. |

## B. Harmless changes (can appear when awake too - to create doubt)

| File | Change |
|---|---|
| `changes/C01_blanket.jpg` | The blanket is folded neatly at the foot of the bed instead of rumpled. |
| `changes/C02_blocks.jpg` | The toy blocks are gone from the floor. |
| `changes/C03_curtains.jpg` | The curtains are fully closed. |
| `changes/C04_book.jpg` | A closed book lies on the bed. |

## C. Dream anomalies (appear only in dreams)

| File | Change |
|---|---|
| `changes/D01_two_clocks.jpg` | A second, identical digital alarm clock hangs on the wall above the bed, display dark and blank. |
| `changes/D02_moon.jpg` | Through the window, an enormous full moon fills almost the whole window. |
| `changes/D03_door_no_handle.jpg` | The door has no handle and no keyhole, just smooth wood. |
| `changes/D04_extra_door.jpg` | A second identical door appears on the back wall, between the window and the bed. |
| `changes/D05_mirror_wrong.jpg` | The mirror shows a reflection of a different room: a bright empty corridor. |
| `changes/D06_upside_lamp.jpg` | The lamp on the nightstand stands upside down, balanced on its shade. |
| `changes/D07_window_wall.jpg` | The window is missing; plain wallpaper where it used to be. |
| `changes/D08_long_room.jpg` | The room looks stretched: the back wall is much farther away, as in a long corridor. |
| `changes/D09_floating_bed.jpg` | The bed floats about 30 cm above the floor, its shadow on the floor below. |
| `changes/D10_wallpaper_eyes.jpg` | The wallpaper pattern is made of small closed eyes. |

## D. The clown (non-lucid dream) - positions in the room

Clown description (use every time):
```
A tall thin jester clown with a black-and-white two-pointed jester hat with bells, white porcelain-like face, black eyes, a very wide grin full of small sharp teeth, black and white striped costume.
```

| File | Change |
|---|---|
| `changes/K01_clown_closet.jpg` | The wardrobe doors are open and the jester clown stands inside among the clothes, staring at the viewer. |
| `changes/K02_clown_under_bed.jpg` | The jester clown's face and two gloved hands peek out from under the bed. |
| `changes/K03_clown_mirror.jpg` | The jester clown is visible only inside the mirror, standing where the viewer should be reflected. |
| `changes/K04_clown_corner.jpg` | The jester clown crouches in the dark shadow under the desk, grinning. |
| `changes/K05_clown_door.jpg` | The door is half open and the jester clown leans in from the dark hallway. |
| `changes/K06_clown_close.jpg` | The jester clown stands very close, filling the right half of the frame, leaning toward the viewer. |

## E. Lucid powers (what you change with your mind)

| File | Change |
|---|---|
| `changes/L01_shadow_balloon.jpg` | Under the desk, instead of the dark shadow, a single shiny balloon floats on a string, softly lit. |
| `changes/L02_closet_sealed.jpg` | The wardrobe doors are shut and wrapped in glowing white light lines, like light ribbons sealing it. |
| `changes/L03_clown_duck.jpg` | Under the desk, where the clown crouched, a big rubber duck wearing a tiny jester hat sits on the floor. |
| `changes/L04_clown_small.jpg` | The jester clown under the desk looks tiny, the size of a toy, sitting sadly on a toy block. |

## F. Reality-check close-ups (full frame, first-person)

| File | Prompt |
|---|---|
| `checks/hand5.jpg` | First-person view of your own open left hand held up in front of your face in a dark bedroom, palm toward you, five fingers, clearly countable. |
| `checks/hand6.jpg` | Same as hand5, same pose and lighting, but the hand has six fingers, subtle and natural looking, clearly countable. |
| `checks/clock_close.jpg` | Close-up of a 1970s digital alarm clock on a nightstand at night, display completely dark and blank. |
| `checks/notebook_close.jpg` | Close-up of an open notebook on a wooden desk at night, pages blank, a pencil beside it. |

---

## G. Videos

| File | Prompt |
|---|---|
| `video/intro.mp4` | First-person lying in bed, looking at the ceiling of a dark child's bedroom, eyelids slowly closing, the image blurs and fades to black. 6 s. |
| `video/wake.mp4` | Black screen, eyes slowly open, blurry then sharp: first-person view of THE ROOM from the base image, lights off. Ends exactly on the base room framing. 4 s. (Used at every wake-up, real or dream - must look identical.) |
| `video/hand5.mp4` | First-person: a hand slowly rises into view in front of the face in a dark bedroom, opens, five fingers. 3 s. |
| `video/hand6.mp4` | Same as hand5 but the hand opens to show six fingers. 3 s. |
| `video/switch_works.mp4` | Close-up of an old round light switch, a finger presses it, the room light comes on. 2 s. |
| `video/switch_dead.mp4` | Same close-up, a finger presses the switch several times, nothing happens, the light stays off. 3 s. |
| `video/fly.mp4` | First-person rising slowly from the floor of THE ROOM toward the ceiling, the ceiling comes closer, passes through it into soft white light. 5 s. |
| `video/fall.mp4` | First-person falling backwards into darkness, the room spins away above, distorted. 4 s. |
| `video/scare_closet.mp4` | The jester clown bursts out of the wardrobe straight at the camera, mouth wide open. 2 s. |
| `video/scare_bed.mp4` | The jester clown crawls fast from under the bed and lunges at the camera. 2 s. |
| `video/scare_mirror.mp4` | The jester clown steps out of the mirror and lunges at the camera. 2 s. |
| `video/scare_corner.mp4` | The jester clown crawls out from under the desk and lunges at the camera. 2 s. |
| `video/clown_lead.mp4` | The jester clown, not threatening, slowly walks to the mirror, looks back at the camera sadly, and steps into the mirror; the mirror surface ripples like water. 6 s. |
| `video/secret_room.mp4` | A mirrored version of the same child's bedroom, slightly different, gray and foggy; the jester clown sits on the edge of the bed with his back half turned, looking at his gloved hand, counting his fingers. 6 s. |
| `video/morning.mp4` | THE ROOM at morning: soft sunlight through the window, dust in the air, calm, light slowly growing brighter. 5 s. |
| `video/nightmare.mp4` | Darkness, the jester clown's grinning face slowly emerges very close to the camera, eyes open, then cut to black. 3 s. |

## H. Screens

| File | Prompt |
|---|---|
| `cover.jpg` | The title "Lucid" in large old serif letters at the top; below, a child's bedroom at night seen through a slightly rippling, dreamlike haze; the jester clown's silhouette faintly visible in the standing mirror. |
| `img/ending_secret.jpg` | The child and the jester clown sitting side by side on the edge of the bed, seen from behind, holding hands, soft light from the window. |
