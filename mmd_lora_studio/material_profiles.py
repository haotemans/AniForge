"""Conservative material-role hints and non-destructive toon refinements."""
import math
import re
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROLES = {'GENERIC', 'FACE', 'SKIN', 'FACE_SHADOW', 'HAIR', 'HAIR_HIGHLIGHT', 'FUR', 'EYE', 'DECAL', 'STOCKING', 'MIXED_BODY'}
# Thin layers are authored to be seen through, so their alpha is genuine.
OVERLAY_ROLES = {'EYE', 'DECAL', 'HAIR_HIGHLIGHT', 'STOCKING'}
ALPHA_MODES = {'SOFT', 'OPAQUE', 'CUTOUT', 'SHEER'}
_ALPHA_PROFILES = {}
_NEXUS_LIGHTMAPS = {
    '体.png': 'Body_LightMap.png',
    '发.png': 'Hair_LightMap.png',
    '裙.png': 'Skirt_LightMap.png',
}


def _alpha_samples(image, sample):
    """Small alpha readback. File/packed images use a scaled private copy."""
    probe = image.copy()
    try:
        if not probe.has_data:
            if probe.filepath and not probe.packed_file:
                probe.filepath = bpy.path.abspath(image.filepath)
                probe.reload()
            if probe.size[0] and probe.size[1]:
                _ = probe.pixels[3]
        if probe.has_data:
            width = max(1, min(sample, image.size[0]))
            height = max(1, min(sample, image.size[1]))
            probe.scale(width, height)
            pixels = np.empty(width * height * 4, dtype=np.float32)
            probe.pixels.foreach_get(pixels)
            return pixels[3::4]
    finally:
        bpy.data.images.remove(probe)
    # Generated images lose their buffer when copied; read the original once.
    width, height = image.size
    if width * height > 1024 * 1024:
        return None
    pixels = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    return pixels[3::4]


def alpha_profile(image, sample=64):
    """Classify a texture's own A channel instead of guessing from its name.

    OPAQUE when the channel carries no transparency, CUTOUT when it is mostly
    0/1 holes and SHEER when a real semi-transparent gradient is present.
    """
    if image is None or image.alpha_mode == 'NONE':
        return 'OPAQUE'
    key = (image.name, tuple(image.size))
    if key in _ALPHA_PROFILES:
        return _ALPHA_PROFILES[key]
    result = 'SHEER'
    try:
        alpha = _alpha_samples(image, sample)
        if alpha is not None and alpha.size:
            mid = np.count_nonzero((alpha > .05) & (alpha < .95)) / alpha.size
            holes = np.count_nonzero(alpha <= .05) / alpha.size
            if mid < .01 and holes < .01:
                result = 'OPAQUE'
            elif mid < .05:
                result = 'CUTOUT'
            else:
                result = 'SHEER'
    except Exception:
        # Unreadable pixels keep the historical verbatim-alpha behaviour.
        result = 'SHEER'
    _ALPHA_PROFILES[key] = result
    return result


def alpha_policy(source, role, style, opacity, image=None):
    """How much of the diffuse texture's alpha may reach the shader.

    'OPAQUE' ignores it, 'CUTOUT' thresholds it, 'SHEER' keeps it and renders
    with smooth alpha blending, 'SOFT' keeps it with the historical dithered
    path. EEVEE's dithered transparency is what turns a genuine sheer veil
    into visible grain at low sample counts, so real gradients must not be
    forced opaque nor left to dither. PGR and Endfield materials are classified
    from their own pixels instead of being pushed to either extreme.
    """
    override = source.get('mmd_lora_alpha') if source else None
    if override in ALPHA_MODES:
        return override
    if role == 'FUR':
        profile = alpha_profile(image)
        # Preserve authored material opacity with smooth blending. A fur
        # texture's continuous alpha gradient must not become viewport grain.
        return 'SHEER' if opacity < .999 else profile
    if role in OVERLAY_ROLES or opacity < .999:
        return 'SOFT'
    if style not in {'PGR', 'ENDFIELD'}:
        return 'SOFT'
    return alpha_profile(image)


def alpha_cutout(tree, texture_alpha, threshold, location):
    node = tree.nodes.new('ShaderNodeMath')
    node.operation = 'GREATER_THAN'; node.location = location
    node.label = 'Alpha test: keep strands, drop holes'
    node.inputs[1].default_value = threshold
    tree.links.new(texture_alpha, node.inputs[0])
    return node.outputs[0]


def material_role(source):
    if not source:
        return 'GENERIC'
    override = source.get('mmd_lora_role')
    if override in ROLES:
        return override
    name = re.sub(r'\.\d{3}$', '', source.name).casefold()
    if name in {'发影', '髮影', '目影', 'hair_shadow', 'eye_shadow'}:
        return 'FACE_SHADOW'
    if name in {'mi_fur', 'mi_fur2', 'tail_fur', 'ear_fur', 'fur', 'fur2', '耳毛', '绒毛'}:
        return 'FUR'
    if name in {'面', '面2', '颜', '顏', '顔', '脸', '臉', '面部', 'face', 'skin_face'}:
        return 'FACE'
    if name in {'身体・脚', '身体·脚', 'mixed_body'}:
        return 'MIXED_BODY'
    if re.fullmatch(r'(?:肌|体肌|skin|skin_body|body_skin|皮肤|皮膚)\d*', name):
        return 'SKIN'
    if name in {'袜', '袜+', '襪', '襪+', '丝袜', '絲襪', 'stocking', 'stockings', 'pantyhose', 'tights'}:
        return 'STOCKING'
    if name in {'目', '白目', '白2', '目白', '目hl', '目光', '目光2', '目+hi', '目++hi',
                '睫毛', '睫', '眉', '睫眉', '眉睫', '瞳', 'eyes', 'iris'}:
        return 'EYE'
    if name in {'体肌+', '体下肌+', 'emo1', 'emo43', 'emo目', 'heng', 'cheek', 'skin_overlay', 'collar_decal'}:
        return 'DECAL'
    if name in {'前发+', '后发+', '前髮+', '後髮+', 'mi_bangs+', 'head+', 'hair_highlight'}:
        return 'HAIR_HIGHLIGHT'
    if name in {'发', '髮', '髪', '头发', '頭髮', '发尾', '發尾', '前发', '后发', '前髮', '後髮', '前髪', '後髪', '變色髮', '马尾', '双马尾',
                'mi_bangs', 'head', 'hair', 'bangs'}:
        return 'HAIR'
    return 'GENERIC'


def alpha_image(image):
    """MMD's depth==32 heuristic disables alpha on some 16-bit RGBA PNGs.

    Recover only the identified overlay's alpha, on a copied Blender image.
    The original image datablock and the file on disk remain untouched.
    """
    if image.alpha_mode != 'NONE':
        return image
    existing = next((img for img in bpy.data.images
                     if img.get('mmd_lora_alpha_source') == image.name), None)
    if existing:
        return existing
    result = image.copy()
    result.name = image.name[:44] + '_LoRAAlpha'
    result['mmd_lora_alpha_source'] = image.name
    result.alpha_mode = 'STRAIGHT'
    if result.source == 'FILE' and not result.packed_file:
        result.reload()
    return result


def nexus_lightmap_image(diffuse, texture_dir=''):
    if diffuse is None:
        return None
    diffuse_name = Path(diffuse.filepath).name if diffuse.filepath else diffuse.name
    lightmap_name = _NEXUS_LIGHTMAPS.get(diffuse_name.casefold())
    if lightmap_name is None:
        return None
    roots = []
    if diffuse.filepath:
        roots.append(Path(bpy.path.abspath(diffuse.filepath)).parent)
    if texture_dir:
        roots.append(Path(bpy.path.abspath(texture_dir)))
    path = next((root / lightmap_name for root in roots if (root / lightmap_name).is_file()), None)
    if path is None:
        return None
    source_path = str(path.resolve())
    cached = next((image for image in bpy.data.images
                   if image.get('mmd_lora_lightmap_source') == source_path), None)
    if cached:
        return cached
    source = bpy.data.images.load(source_path, check_existing=True)
    image = source.copy()
    image.name = source.name + '_AniForge'
    image['mmd_lora_lightmap_source'] = source_path
    image.colorspace_settings.name = 'Non-Color'
    return image


def nexus_lightmap_color(tree, color, image, uv):
    texture = tree.nodes.new('ShaderNodeTexImage')
    texture.image = image
    texture.label = 'Nexus: packed local light mask'
    texture.location = (-650, -520)
    tree.links.new(uv, texture.inputs['Vector'])
    luminance = tree.nodes.new('ShaderNodeRGBToBW')
    luminance.location = (-420, -520)
    tree.links.new(texture.outputs['Color'], luminance.inputs['Color'])
    strength = tree.nodes.new('ShaderNodeMath')
    strength.operation = 'MULTIPLY'
    strength.inputs[1].default_value = .5
    strength.location = (-200, -520)
    tree.links.new(luminance.outputs['Val'], strength.inputs[0])
    floor = tree.nodes.new('ShaderNodeMath')
    floor.operation = 'ADD'
    floor.inputs[1].default_value = .5
    floor.location = (0, -520)
    tree.links.new(strength.outputs[0], floor.inputs[0])
    multiply = tree.nodes.new('ShaderNodeMixRGB')
    multiply.blend_type = 'MULTIPLY'
    multiply.inputs[0].default_value = 1
    multiply.location = (220, -360)
    multiply.label = 'Nexus: preserve baked light-map detail'
    tree.links.new(color, multiply.inputs[1])
    tree.links.new(floor.outputs[0], multiply.inputs[2])
    return multiply.outputs[0]


def face_light(tree, settings, minimum=None, role='Face', style='GENERIC'):
    geometry = tree.nodes.new('ShaderNodeNewGeometry'); geometry.location = (-760, -470)
    geometry.label = role+': smooth normals, independent of cast shadows'
    dot = tree.nodes.new('ShaderNodeVectorMath'); dot.operation = 'DOT_PRODUCT'; dot.location = (-540, -470)
    front = math.radians(settings.front)
    side = Vector((math.cos(front), math.sin(front), 0))
    forward = Vector((math.sin(front), -math.cos(front), 0))
    dot.inputs[1].default_value = (side * .3 + forward * .8 + Vector((0, 0, .5))).normalized()
    tree.links.new(geometry.outputs['Normal'], dot.inputs[0])
    ramp = tree.nodes.new('ShaderNodeValToRGB'); ramp.location = (-310, -470)
    ramp.label = role+' fill (no SDF texture required)'
    ramp.color_ramp.interpolation = 'EASE'
    ramp.color_ramp.elements[0].position = 0
    low = settings.face_fill if minimum is None else minimum
    if style == 'PGR':
        low *= .88
    ramp.color_ramp.elements[0].color = (low, low * .995, low * .99, 1)
    ramp.color_ramp.elements[1].position = .85
    high = .96 if style == 'PGR' else 1
    ramp.color_ramp.elements[1].color = (high, high, high, 1)
    tree.links.new(dot.outputs['Value'], ramp.inputs[0])
    return ramp.outputs['Color']


def hair_color(tree, color):
    # A restrained cool lift plus a smooth rim keeps dark albedo from crushing
    # into a silhouette; it is not the source model's bright zig-zag overlay.
    lift = tree.nodes.new('ShaderNodeMixRGB'); lift.blend_type = 'ADD'
    lift.location = (210, 300); lift.label = 'Hair: retain dark strand detail'
    lift.inputs[0].default_value = 1
    lift.inputs[2].default_value = (.004, .0045, .006, 1)
    tree.links.new(color, lift.inputs[1])
    facing = tree.nodes.new('ShaderNodeLayerWeight'); facing.location = (-300, -720)
    power = tree.nodes.new('ShaderNodeMath'); power.operation = 'POWER'; power.location = (-80, -720)
    power.inputs[1].default_value = 3
    tree.links.new(facing.outputs['Facing'], power.inputs[0])
    rim = tree.nodes.new('ShaderNodeMixRGB'); rim.blend_type = 'ADD'; rim.location = (430, 300)
    rim.label = 'Hair: subtle broad sheen'
    rim.inputs[2].default_value = (.018, .021, .029, 1)
    tree.links.new(lift.outputs[0], rim.inputs[1])
    tree.links.new(power.outputs[0], rim.inputs[0])
    return rim.outputs[0]


def mixed_body_light(tree, albedo, cel_light, settings, style='GENERIC'):
    """Fill skin-colored regions of Lily's shared skin/lace/boot atlas.

    The mask is limited to this explicit role. Cool cloth, dark corset panels
    and saturated metal retain cel lighting. No source pixels or UVs change.
    """
    separate = tree.nodes.new('ShaderNodeSeparateColor'); separate.mode = 'HSV'
    separate.label = 'Mixed body: skin-colored atlas regions'; separate.location = (-510, -900)
    tree.links.new(albedo, separate.inputs[0])

    def math_node(operation, a, value=None, b=None):
        node = tree.nodes.new('ShaderNodeMath'); node.operation = operation
        tree.links.new(a, node.inputs[0])
        if b is not None:
            tree.links.new(b, node.inputs[1])
        else:
            node.inputs[1].default_value = value
        return node.outputs[0]

    red_orange = math_node('LESS_THAN', separate.outputs[0], value=.11)
    pink = math_node('GREATER_THAN', separate.outputs[0], value=.94)
    hue = math_node('MAXIMUM', red_orange, b=pink)
    value = tree.nodes.new('ShaderNodeValToRGB'); value.label = 'Skin: exclude dark fabric'
    value.color_ramp.interpolation = 'EASE'
    value.color_ramp.elements[0].position = .18
    value.color_ramp.elements[0].color = (0, 0, 0, 1)
    value.color_ramp.elements[1].position = .30
    value.color_ramp.elements[1].color = (1, 1, 1, 1)
    tree.links.new(separate.outputs[2], value.inputs[0])
    saturation = tree.nodes.new('ShaderNodeValToRGB'); saturation.label = 'Skin: exclude saturated metal'
    saturation.color_ramp.interpolation = 'EASE'
    saturation.color_ramp.elements[0].position = .60
    saturation.color_ramp.elements[0].color = (1, 1, 1, 1)
    saturation.color_ramp.elements[1].position = .78
    saturation.color_ramp.elements[1].color = (0, 0, 0, 1)
    tree.links.new(separate.outputs[1], saturation.inputs[0])
    mask = math_node('MULTIPLY', hue, b=value.outputs[0])
    mask = math_node('MULTIPLY', mask, b=saturation.outputs[0])
    mix = tree.nodes.new('ShaderNodeMixRGB'); mix.blend_type = 'MIX'
    mix.label = 'Mixed body: soft skin, retain clothing light'; mix.location = (-40, -520)
    tree.links.new(mask, mix.inputs[0])
    tree.links.new(cel_light, mix.inputs[1])
    tree.links.new(face_light(tree, settings, minimum=.90, role='Body skin', style=style), mix.inputs[2])
    return mix.outputs[0]
