"""EEVEE render verification of the PGR alpha classifier, at viewport-like samples.

Run with:
    blender --background --factory-startup --python tests/blender_alpha_render.py

Four panels exercise the real toon_material() output, not just node wiring:
  opaque         -> OPAQUE   (solid, no grain)
  cutout         -> CUTOUT   (0/1 strands, no mid-alpha veil)
  sheer_blended  -> SHEER    (smooth 50% veil via BLENDED)
  sheer_dithered -> SOFT     (the old verbatim path, DITHERED grain)

The gradient only varies horizontally, so vertical neighbour difference is a
clean measure of dither noise: BLENDED must remove it without changing the
average coverage.
"""
import sys
from pathlib import Path

import numpy as np
import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mmd_lora_studio as addon

OUT = ROOT / 'test_output' / 'pgr_alpha_render'
TEX = OUT / 'textures'
OUT.mkdir(parents=True, exist_ok=True)
TEX.mkdir(parents=True, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
addon.register()
scene = bpy.context.scene
settings = scene.ml_settings
engines = scene.render.bl_rna.properties['engine'].enum_items.keys()
scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in engines else 'BLENDER_EEVEE'
N = 128
scene.render.resolution_x = scene.render.resolution_y = N
scene.render.resolution_percentage = 100
scene.render.film_transparent = True
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGBA'
scene.eevee.taa_render_samples = 16
scene.view_settings.view_transform = 'Standard'


def make_png(name, fn, size=32):
    img = bpy.data.images.new(name, width=size, height=size, alpha=True)
    data = []
    for y in range(size):
        for x in range(size):
            data.extend(fn(x, y, size))
    img.pixels.foreach_set(data)
    img.alpha_mode = 'STRAIGHT'
    img.filepath_raw = str(TEX / (name + '.png'))
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)
    loaded = bpy.data.images.load(str(TEX / (name + '.png')))
    loaded.alpha_mode = 'STRAIGHT'
    return loaded


opaque = make_png('pgr_opaque', lambda x, y, s: (.55, .33, .24, 1.0))
cutout = make_png('pgr_cutout', lambda x, y, s: (.14, .10, .09, 1.0 if (x // 4) % 2 == 0 else 0.0))
sheer = make_png('pgr_sheer', lambda x, y, s: (.90, .90, .93, .12 + .76 * x / (s - 1)))

cam_data = bpy.data.cameras.new('VerifyCam')
cam = bpy.data.objects.new('VerifyCam', cam_data)
scene.collection.objects.link(cam)
cam.location = (0, 0, 4)
cam_data.type = 'ORTHO'
cam_data.ortho_scale = 1.2
scene.camera = cam

cases = [
    ('opaque', opaque, None, 'OPAQUE'),
    ('cutout', cutout, None, 'CUTOUT'),
    ('sheer_blended', sheer, None, 'SHEER'),
    ('sheer_dithered', sheer, 'SOFT', 'SOFT'),
]

panels = []
for label, image, override, expect in cases:
    src = bpy.data.materials.new('src_' + label)
    src.use_nodes = True
    base = src.node_tree.nodes.new('ShaderNodeTexImage')
    base.name = 'mmd_base_tex'
    base.image = image
    if override:
        src['mmd_lora_alpha'] = override
    mat = addon.toon_material(src, 'PGR', settings)
    mode = mat['mmd_lora_alpha_mode']
    assert mode == expect, f'{label}: expected {expect}, got {mode}'
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 0, 0))
    plane = bpy.context.object
    plane.data.materials.append(mat)
    path = OUT / (label + '.png')
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    result = bpy.data.images.load(str(path))
    rgba = np.array(result.pixels[:], dtype=np.float32).reshape(N, N, 4)
    bpy.data.images.remove(result)
    bpy.data.objects.remove(plane, do_unlink=True)
    panels.append((label, mode, rgba))


def stats(rgba):
    a = rgba[32:96, 32:96, 3]
    v = float(np.abs(np.diff(a, axis=0)).mean())
    h = float(np.abs(np.diff(a, axis=1)).mean())
    mid = float(np.count_nonzero((a > .05) & (a < .95)) / a.size)
    return float(a.mean()), float(a.std()), v, h, mid, len(np.unique(np.round(a, 2)))


print('=== PGR ALPHA RENDER CHECK (16 samples, transparent film) ===')
results = {}
for label, mode, rgba in panels:
    results[label] = stats(rgba)
    mean, std, v, h, mid, levels = results[label]
    print(f'{label:16s} mode={mode:7s} mean={mean:.3f} std={std:.3f} '
          f'v_noise={v:.4f} h_grad={h:.4f} mid={mid:.2f} levels={levels}')

overview = np.concatenate([p[2] for p in panels], axis=1)
comp = bpy.data.images.new('PGR alpha overview', width=N * len(panels), height=N, alpha=True)
comp.pixels.foreach_set(np.asarray(overview, dtype=np.float32).ravel())
comp.save_render(str(OUT / 'pgr_alpha_compare.png'), scene=scene)

op, cut = results['opaque'], results['cutout']
bl, di = results['sheer_blended'], results['sheer_dithered']
assert op[0] > .99 and op[1] < .01 and op[2] < .01, 'opaque must be solid and grain-free'
# A cut-out has no dither grain; the small mid-alpha share is MSAA on the
# 0/1 strand borders, not a translucent veil (sheer panels sit at 1.00).
assert cut[2] < .01 and cut[4] < .15, 'cutout must be clean, with only edge AA'
assert abs(bl[0] - di[0]) < .10, 'both sheer paths must keep the same average coverage'
assert bl[2] < di[2] * .5, 'BLENDED must remove the dithered grain'
print('PGR_ALPHA_RENDER_OK')
