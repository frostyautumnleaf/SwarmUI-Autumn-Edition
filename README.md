<div align="center">

# 🍂 SwarmUI · Autumn Edition

**A calmer, redesigned studio for local image and video generation.**

Built on [SwarmUI](https://github.com/mcmonkeyprojects/SwarmUI) by mcmonkey4eva

[Screenshots](#screenshots) · [Themes](#themes) · [What is different](#what-is-different) · [Quick start](#quick-start) · [Credits](#credits-and-license)

<img src=".github/images/studio.jpg" alt="The Generate page: parameters on the left, the current image in the middle, the batch on the right and history below" width="100%">

</div>

## Screenshots

<table>
<tr>
<td width="50%"><img src=".github/images/viewer.jpg" alt="Full view with the details panel"><p align="center"><b>Full view</b><br>The picture, its prompts and settings, and every action beside it.</p></td>
<td width="50%"><img src=".github/images/history.jpg" alt="History shown as cards"><p align="center"><b>History cards</b><br>Browse past generations with their prompts at a glance.</p></td>
</tr>
<tr>
<td colspan="2"><img src=".github/images/prompts.jpg" alt="The Prompts tab with saved prompt cards"><p align="center"><b>Prompts</b><br>Save a prompt pair once, then drag its card onto the composer.</p></td>
</tr>
</table>

## Themes

The screenshots above use **Modern Dark**, the default. **Modern Dark (Solid)** is the same design for those who want a stiller, flatter screen.

<img src=".github/images/studio-solid.jpg" alt="The Generate page in the Modern Dark (Solid) theme: opaque panels on a dark background with a dot pattern" width="100%">

| | Modern Dark | Modern Dark (Solid) |
|---|---|---|
| Background | Soft coloured glows that drift slowly | Plain dark with a fine dot pattern |
| Panels | Let the glow show through | Opaque |
| Activity colour | Controls and glows change with it | Controls and accent dots change with it |

The activity colour is rust orange when idle, gold while generating, green on success and red on an error. Switch themes under **User → User Settings → Theme**; the change applies right away.

## Made with it

<table>
<tr><td><img src=".github/images/gen-fox.jpg" alt="fox"></td><td><img src=".github/images/gen-lake_cabin.jpg" alt="lake cabin"></td><td><img src=".github/images/gen-window_cat.jpg" alt="window cat"></td><td><img src=".github/images/gen-birch_road.jpg" alt="birch road"></td></tr>
<tr><td><img src=".github/images/gen-still_life.jpg" alt="still life"></td><td><img src=".github/images/gen-lighthouse.jpg" alt="lighthouse"></td><td><img src=".github/images/gen-balloon.jpg" alt="balloon"></td><td><img src=".github/images/gen-library.jpg" alt="library"></td></tr>
</table>

<p align="center"><sub>Generated locally with Stable Diffusion XL 1.0.</sub></p>

## What is different

- **Redesigned interface:** new cards, popups, menus, viewer and server pages in one dark style.
- **Prompts tab:** saved positive and negative prompts, in folders, applied by drag and drop.
- **MiniMax H3 video tools:** prompt compiling with a local language model, long videos clip by clip, and memory optimizations.
- **ComfyUI launch options:** switch flags on from a searchable menu that says what each one does.
- **Sandboxed launcher (Linux):** run with your GPU and no network at all.

## Quick start

```bash
git clone https://github.com/frostyautumnleaf/SwarmUI-Autumn-Edition
cd SwarmUI-Autumn-Edition
./launch-linux.sh
```

Needs Git, Python 3.11 or 3.12, and the .NET 8 SDK. The first launch opens the installer at `http://localhost:7801`.

This fork is developed on Linux. `launch-windows.bat` and `launch-macos.sh` come from upstream unchanged and have not been tested with it.

## Credits and license

Autumn Edition is a personal fork of [SwarmUI](https://github.com/mcmonkeyprojects/SwarmUI) by [mcmonkey4eva](https://github.com/mcmonkey4eva). It is not affiliated with or supported by the upstream project; for the engine underneath, see the [upstream documentation](https://github.com/mcmonkeyprojects/SwarmUI/tree/master/docs).

SwarmUI is by Alex "mcmonkey" Goodwin and is under the [MIT license](LICENSE.txt). This fork keeps that license.

<details>
<summary><b>Third-party components and notices</b></summary>

This project:
- embeds a copy of [7-zip](https://7-zip.org/download.html) (LGPL).
- has the ability to auto-install [comfyui-autumn-edition](https://github.com/frostyautumnleaf/comfyui-autumn-edition), a version of [ComfyUI](https://github.com/comfyanonymous/ComfyUI) (GPL).
- has the option to use as a backend [AUTOMATIC1111/stable-diffusion-webui](https://github.com/AUTOMATIC1111/stable-diffusion-webui) (AGPL).
- can automatically install [christophschuhmann/improved-aesthetic-predictor](https://github.com/christophschuhmann/improved-aesthetic-predictor) (Apache2) and [yuvalkirstain/PickScore](https://github.com/yuvalkirstain/PickScore) (MIT).
- can automatically install [git-for-windows](https://git-scm.com/download/win) (GPLv2).
- can automatically install MIT/BSD/Apache2/PythonSoftwareFoundation pip packages: [spandrel](https://pypi.org/project/spandrel/), [dill](https://pypi.org/project/dill/), [imageio-ffmpeg](https://pypi.org/project/imageio-ffmpeg/), [opencv-python-headless](https://pypi.org/project/opencv-python-headless/), [matplotlib](https://pypi.org/project/matplotlib/), [rembg](https://pypi.org/project/rembg/), [kornia](https://pypi.org/project/kornia/), [Cython](https://pypi.org/project/Cython/)
- can automatically install [ultralytics](https://github.com/ultralytics/ultralytics) (AGPL) for `YOLOv8` face detection (ie `SwarmYoloDetection` node or `<segment:yolo-...>` syntax usage may become subject to AGPL terms),
- can automatically install [insightface](https://github.com/deepinsight/insightface) (MIT) for `IP Adapter - Face` support
- uses [JSON.NET](https://github.com/JamesNK/Newtonsoft.Json) (MIT), [FreneticUtilities](https://github.com/FreneticLLC/FreneticUtilities) (MIT), [LiteDB](https://github.com/mbdavid/LiteDB) (MIT), [Magick.NET](https://github.com/dlemstra/Magick.NET) (Apache2), [ATL.NET](https://github.com/Zeugma440/atldotnet) (MIT)
- embeds copies of web assets from [BootStrap](https://getbootstrap.com/) (MIT), [Select2](https://select2.org/) (MIT), [JQuery](https://jquery.com/) (MIT), [exif-reader](https://github.com/mattiasw/ExifReader) (MPL-2.0), [music-metadata](https://github.com/Borewit/music-metadata) (MIT).
- contains some icons from [Cristian Munoz](https://www.figma.com/community/file/1311159026125960259/7000-free-ui-icons) (CC-BY-4.0), the font [inter by rsms](https://github.com/rsms/inter) (OFL), [Unifont by GNU](https://unifoundry.com/unifont/) (OFL), [Material Symbols Outlined by Google](https://fonts.google.com/icons) (Apache2).
- can be used to install some custom node packs, which have individual license notices for any non-pure-FOSS licenses before install.
- supports user-built extensions which may have their own licenses or legal conditions.

SwarmUI itself is under the MIT license, however some usages may be affected by the GPL variant licenses of connected projects list above, and note that any models used have their own licenses.

#### Previous License

(For updates prior to June 2024)

The MIT License (MIT)
Copyright (c) 2024 Stability AI

#### License

The MIT License (MIT)

Copyright (c) 2024-2026 Alex "mcmonkey" Goodwin

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

</details>
