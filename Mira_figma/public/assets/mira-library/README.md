# Mira — Godot Visual Novel Sprite Library

72 transparent PNG sprites across eight categories, prepared for **Abyssal Chronicle**.

## Import into Godot

1. Copy the `sprites/` folder and `manifest.json` into your Godot project's `res://art/characters/mira/` directory.
2. Godot imports each PNG as a texture automatically.
3. Set Filter to `Linear` for scaled visual-novel portraits, or `Nearest` only if your project uses pixel rendering.
4. Keep sprite nodes bottom-centered for full-body sets. Facial sets use a consistent cell canvas within each category.

All output sprites are RGBA PNGs with transparent backgrounds. The `source-sheets/` folder contains both original generated sheets and `_transparent` sheet versions. Sprite names and dimensions are indexed in `manifest.json`.
