# Lip-sync test clips

15 short clips that show whether sound and picture match on a TV, soundbar or receiver, plus the guide and script to make them yourself.

**[Download the clips](https://www.dropbox.com/scl/fo/wx8yxs63jnj1vzt1nzw4l/AL78ixwLtUE3lHXo0_VyhoA?rlkey=vr9c0189z6mesdvs192hg95r2&dl=0)** (82 MB for all of them)

> **Warning: bright flashes.** Each clip flashes the whole screen white 12 times, about once every 2 seconds. Do not watch if you are sensitive to flashing light.

Every clip is 27.5 seconds long: black, then 12 white flashes. A short beep starts on the same frame as each flash. If you see the flash first, the sound is late. If you hear the beep first, the sound is early.

There is one clip per format because many TVs and soundbars delay each format differently.

| Clip | Picture | Sound | Beep starts after the flash by |
|---|---|---|---|
| 01 | Dolby Vision 8.1 | TrueHD Atmos 7.1 | 0.1 ms |
| 02 | SDR | DTS-HD MA 5.1 | 1.4 ms |
| 03 | Dolby Vision 8.1 | DTS-HD MA 5.1 | 1.4 ms |
| 04 | Dolby Vision 8.1 | DTS-HD MA 7.1 | 1.2 ms |
| 05 | SDR | E-AC3 5.1 | 5.5 ms |
| 06 | Dolby Vision 8.1 | E-AC3 5.1 | 5.5 ms |
| 07 | HDR10 | DTS-HD MA 7.1 | 1.2 ms |
| 08 | HDR10 | DTS-HD MA 5.1 | 1.4 ms |
| 09 | SDR | AC3 5.1 | 5.5 ms |
| 10 | SDR | DTS 5.1 | 10.8 ms |
| 11 | SDR | TrueHD 5.1 | 0.1 ms |
| 12 | HDR10 | E-AC3 5.1 | 5.5 ms |
| 13 | HDR10 | TrueHD Atmos 7.1 | 0.1 ms |
| 14 | HDR10 | DTS 5.1 | 10.8 ms |
| 15 | Dolby Vision 8.1 | AC3 5.1 | 5.5 ms |

The last column is the delay inside the file itself, as decoded by FFmpeg. It is the middle value of the 12 beeps. Subtract it from what you measure. `manifest.json` has the exact value for every beep. SDR clips are 1080p and the others are 2160p, all at 23.976 frames per second.

## Using the clips

1. Turn on **passthrough** in your player, so the TV or soundbar decodes the sound. Set the player's own audio delay to 0.
2. Let the player switch the TV to the clip's frame rate (23.976 Hz) if it can.
3. Play a clip and film the screen in slow motion with a phone. 240 frames per second works well. Keep the sound on.
4. Step through the video. Count the frames from the first bright frame to the start of the beep. At 240 frames per second, one frame is 4.2 ms.
5. Subtract the value in the table. Sound also needs 2.9 ms to travel each metre from the speaker to the phone.
6. Skip the first two flashes, use the middle value of the rest, then play the clip a few more times. Some devices start with a different delay each time.

A phone can have its own small error between picture and sound. Comparing two formats with the same phone cancels it.

## Making the clips yourself

You need [FFmpeg](https://ffmpeg.org/download.html) with libx264 and libx265. The commands below work in PowerShell, Command Prompt, macOS and Linux. They were tested in PowerShell with FFmpeg 9.0.2.

### 1. The picture

The clip has 660 frames. The first flash is frame 88, a new one starts every 44 frames, and each lasts 4 frames.

SDR:

```
ffmpeg -f lavfi -i "color=black:s=1920x1080:r=24000/1001,format=yuv420p,lutyuv=y=200:enable='between(n,88,615)*lt(mod(n-88,44),4)',setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv" -frames:v 660 -c:v libx264 -preset veryfast -crf 16 -bf 0 -g 44 sdr.mkv
```

HDR10 (the flash is about 200 nits):

```
ffmpeg -f lavfi -i "color=black:s=3840x2160:r=24000/1001,format=yuv420p10le,lutyuv=y=573:enable='between(n,88,615)*lt(mod(n-88,44),4)',setparams=color_primaries=bt2020:color_trc=smpte2084:colorspace=bt2020nc:range=tv" -frames:v 660 -c:v libx265 -preset ultrafast -crf 18 -x265-params "keyint=44:min-keyint=44:scenecut=0:bframes=0:hdr10=1:repeat-headers=1:master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,1):max-cll=1000,200" hdr10.mkv
```

### 2. The beeps

A 1500 Hz tone in the centre speaker, 40 ms long. One video frame is exactly 2002 sound samples at 48 kHz, so frame 88 is sample 176176 and 44 frames are 88088 samples.

```
ffmpeg -f lavfi -i "aevalsrc=exprs='0|0|0.5*sin(2*PI*1500*mod(n-176176,88088)/48000)*between(n,176176,1233231)*lt(mod(n-176176,88088),1920)|0|0|0':c=5.1:s=48000:d=27.5275" -c:a pcm_s16le beeps.wav
```

### 3. The sound formats

```
ffmpeg -i beeps.wav -c:a ac3 -b:a 640k beeps.ac3
ffmpeg -i beeps.wav -c:a eac3 -b:a 640k beeps.ec3
ffmpeg -i beeps.wav -c:a dca -strict -2 -b:a 1509k beeps.dts
ffmpeg -i beeps.wav -c:a truehd -strict -2 beeps.thd
```

### 4. Join picture and sound

```
ffmpeg -i sdr.mkv -i beeps.ac3 -map 0:v -map 1:a -c copy "SDR AC3.mkv"
```

Change the two input files for the other formats. `-c copy` matters: without it FFmpeg encodes the sound again.

That covers clips 05, 09, 10, 11, 12 and 14. Clips made this way were within 1 ms of the ones in the download.

## Atmos, Dolby Vision and DTS-HD MA

These need the script, which also builds the clips above and checks every file. Install Python 3.9 or newer, then:

```
pip install numpy
python make_clips.py
```

The clips appear in `clips/`. Put samples in the `samples/` folder to unlock more formats. The script skips a format if its sample is missing and tells you which one it needs. Only use files you have the right to use.

| File in `samples/` | What it is | Unlocks |
|---|---|---|
| `atmos.thd` | The beeps as TrueHD Atmos, see below | 13, and 01 with `dv.mkv` |
| `dv.mkv` | Any Dolby Vision **profile 8.1** video | 06 and 15 |
| `dtshd51.mkv` | Any video with a DTS-HD MA 5.1 track | 02 and 08, and 03 with `dv.mkv` |
| `dtshd71.mkv` | Any video with a DTS-HD MA 7.1 track | 07, and 04 with `dv.mkv` |

**Atmos.** FFmpeg cannot make Atmos. I used [Dolby_enc](https://github.com/almirus/Dolby_enc) (commit 4346129), an experimental encoder. Its licence allows non-commercial use only. Run the script once so that it writes `beeps_12.wav`, then:

```
ddp-atmos -i clips/parts/beeps_12.wav -o samples/atmos.thd --codec truehd --atmos --input-layout 7.1.4
```

Run the script again afterwards.

**Dolby Vision.** The script copies one metadata record (about 200 bytes) from your sample and puts it behind every frame of the test picture. libx265 then writes the finished stream. No picture from the sample is used.

**DTS-HD MA.** There is no free encoder for this format. The script looks through the first 45 seconds of your sample for a silent moment and a sudden loud start. It repeats the silence and inserts 43 ms of the loud part at each flash, without encoding it again. So these clips tick or thump instead of beeping. If it finds nothing usable, try another sample, or add more (`dtshd51-2.mkv` and so on). DTS sound comes in blocks of 10.7 ms, so in these clips the beeps drift by up to 5.7 ms from first to last. `manifest.json` lists the exact values.

## How the check works

The script decodes every finished file. It stops if a flash is on the wrong frame or a beep is missing. Then it measures the time from each flash to its beep and writes it to `manifest.json`. Without this check, an error in the clip would look like a delay in your TV.

## Limits

- The delay in the table comes from FFmpeg's decoder. Another decoder, such as the one in your soundbar, may differ slightly.
- The clips do not cover Dolby Vision profiles 5 and 7, HDR10+, HLG or 50/60 Hz.
- The Atmos sound uses fixed channels, not moving objects.

## Licence

The script and this guide are under the [MIT licence](LICENSE). The downloaded clips are only meant for testing your own equipment.

This is an independent project. It is not connected to Dolby, DTS or FFmpeg, and their names are used only to say which format a clip has.
