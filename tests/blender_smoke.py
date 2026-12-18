"""Run with Blender --background --factory-startup --python tests/blender_smoke.py."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import bpy
from mathutils import Vector
import mmd_lora_studio as addon

bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
addon.register()
scene = bpy.context.scene
settings = scene.ml_settings
bpy.ops.object.armature_add(location=(0, 0, 0))
rig = bpy.context.object; rig.name = 'SmokeRig'
bpy.ops.object.mode_set(mode='EDIT')
rig.data.edit_bones[0].name = 'body'
for name, head, tail in [('頭', (0, 0, 1.5), (0, 0, 1.9)),
                         ('左腕', (.3, 0, 1.4), (.75, 0, 1.4)),
                         ('右腕', (-.3, 0, 1.4), (-.75, 0, 1.4)),
                         ('左ひじ', (.75, 0, 1.4), (1, 0, 1.4)),
                         ('右ひじ', (-.75, 0, 1.4), (-1, 0, 1.4)),
                         ('左手首', (1, 0, 1.4), (1.1, 0, 1.4)),
                         ('右手首', (-1, 0, 1.4), (-1.1, 0, 1.4)),
                         ('下半身', (0, 0, .9), (0, 0, 1.0)),
                         ('上半身', (0, 0, .9), (0, 0, 1.4))]:
    bone = rig.data.edit_bones.new(name); bone.head = head; bone.tail = tail
for child, parent in [('下半身', 'body'), ('上半身', 'body'), ('頭', '上半身'),
                      ('左腕', '上半身'), ('右腕', '上半身'), ('左ひじ', '左腕'), ('右ひじ', '右腕'),
                      ('左手首', '左ひじ'), ('右手首', '右ひじ')]:
    rig.data.edit_bones[child].parent = rig.data.edit_bones[parent]
bpy.ops.object.mode_set(mode='OBJECT')

def sphere(name, location, scale, color):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, location=location)
    obj = bpy.context.object; obj.name = name; obj.scale = scale; obj.parent = rig
    mat = bpy.data.materials.new(name); mat.diffuse_color = (*color, 1)
    obj.data.materials.append(mat)
    return obj

body = sphere('Coat', (0, 0, .9), (.32, .2, .58), (.1, .22, .65))
head = sphere('Face', (0, 0, 1.65), (.25, .22, .29), (.8, .55, .42))
for x in [-.09, .09]:
    sphere('Eye', (x, -.207, 1.7), (.033, .025, .04), (.02, .025, .035))
for x in [-.13, .13]:
    sphere('Boot', (x, 0, .25), (.1, .13, .3), (.04, .04, .06))
head.shape_key_add(name='Basis')
blink = head.shape_key_add(name='まばたき')
for point in blink.data:
    point.co.z *= .97
structural = head.shape_key_add(name='BodyProportion'); structural.value = .3
settings.armature = rig
settings.output = str(ROOT / 'test_output')
settings.resolution = 256
settings.trigger = 'smoke_character'
texture_dir = ROOT / 'test_output' / 'textures'
texture_dir.mkdir(parents=True, exist_ok=True)
tex = bpy.data.images.new('Coat test diffuse', width=4, height=4, alpha=True)
tex.generated_color = (.1, .22, .65, 1)
tex.filepath_raw = str(texture_dir / 'Coat_BaseColor.png')
tex.file_format = 'PNG'; tex.save()
settings.textures = str(texture_dir)
assert bpy.ops.ml.assign_textures() == {'FINISHED'}
coat_source = body.active_material
assert addon.diffuse_image(coat_source) is not None
source_image = addon.diffuse_image(coat_source)
source_image.filepath = '//missing/Coat_BaseColor.png'
assert bpy.ops.ml.textures() == {'FINISHED'}
assert Path(source_image.filepath).is_file()
# Regression: a real MMD material has multiple image roles and material alpha.
regression = bpy.data.materials.new('MMD regression'); regression.use_nodes = True
nodes = regression.node_tree.nodes
base = nodes.new('ShaderNodeTexImage'); base.name = 'mmd_base_tex'; base.image = source_image
toon = nodes.new('ShaderNodeTexImage'); toon.name = 'mmd_toon_tex'; toon.image = tex
group = bpy.data.node_groups.new('MMDAlphaRegression', 'ShaderNodeTree')
group.interface.new_socket(name='Alpha', in_out='INPUT', socket_type='NodeSocketFloat')
shader = nodes.new('ShaderNodeGroup'); shader.node_tree = group; shader.name = 'mmd_shader'
shader.inputs['Alpha'].default_value = .25
assert addon.diffuse_image(regression) == source_image
converted = addon.toon_material(regression, 'HSR')
assert converted.get('mmd_lora_preserved_layer')
assert abs(converted.node_tree.nodes['mmd_shader'].inputs['Alpha'].default_value - .25) < .0001
shader.inputs['Alpha'].default_value = 0
converted_hidden = addon.toon_material(regression, 'HSR')
assert converted_hidden.node_tree.nodes['mmd_shader'].inputs['Alpha'].default_value == 0
# Role profiles recover disabled PNG alpha on a private image datablock.
from mmd_lora_studio.material_profiles import material_role, alpha_image
source_image.alpha_mode = 'NONE'
restored_alpha = alpha_image(source_image)
assert restored_alpha != source_image and restored_alpha.alpha_mode == 'STRAIGHT'
assert source_image.alpha_mode == 'NONE'
assert alpha_image(source_image) == restored_alpha
source_image.alpha_mode = 'STRAIGHT'
regression.name = 'MI_Bangs+'
shader.inputs['Alpha'].default_value = 1
assert material_role(regression) == 'HAIR_HIGHLIGHT'
profiled_hair = addon.toon_material(regression, 'WUWA', settings)
assert profiled_hair['mmd_lora_role'] == 'HAIR_HIGHLIGHT'
assert abs(next(n for n in profiled_hair.node_tree.nodes if n.type == 'MATH').inputs[1].default_value - settings.hair_highlight_strength) < .0001
regression.name = '发影'
shader.inputs['Alpha'].default_value = .25
profiled_shadow = addon.toon_material(regression, 'ENDFIELD', settings)
assert abs(profiled_shadow.node_tree.nodes['mmd_shader'].inputs['Alpha'].default_value - .25 * settings.face_shadow_strength) < .0001
assert shader.inputs['Alpha'].default_value == .25
regression.name = '顏'
shader.inputs['Alpha'].default_value = 1
profiled_face = addon.toon_material(regression, 'GENSHIN', settings)
assert profiled_face['mmd_lora_role'] == 'FACE'
assert any(n.type == 'NEW_GEOMETRY' for n in profiled_face.node_tree.nodes)
assert not any(n.type == 'SHADERTORGB' for n in profiled_face.node_tree.nodes)
# Mingyin's neck skin and reversed brow/lash naming need explicit profiles.
regression.name = '肌1'
assert material_role(regression) == 'SKIN'
mingyin_skin = addon.toon_material(regression, 'NEVERNESS', settings)
assert mingyin_skin['mmd_lora_soft_light']
assert not any(n.type == 'SHADERTORGB' for n in mingyin_skin.node_tree.nodes)
other_skin = addon.toon_material(regression, 'HSR', settings)
assert any(n.type == 'SHADERTORGB' for n in other_skin.node_tree.nodes)
regression.name = '前发'
mingyin_hair = addon.toon_material(regression, 'NEVERNESS', settings)
assert mingyin_hair['mmd_lora_soft_light']
assert not any(n.type == 'SHADERTORGB' for n in mingyin_hair.node_tree.nodes)
other_hair = addon.toon_material(regression, 'WUWA', settings)
assert any(n.type == 'SHADERTORGB' for n in other_hair.node_tree.nodes)
# PGR classifies the texture's real alpha: opaque, 0/1 cut-out or sheer.
def alpha_fixture(name, alphas):
    fixture = bpy.data.images.new(name, width=4, height=4, alpha=True)
    fixture.pixels.foreach_set([channel for a in alphas for channel in (.8, .8, .8, a)])
    path = texture_dir / (name.replace(' ', '_') + '.png')
    fixture.filepath_raw = str(path); fixture.file_format = 'PNG'; fixture.save()
    # Real PMX textures are file-backed; generated images lose their buffer
    # when copied, which would not exercise the actual sampling path.
    return bpy.data.images.load(str(path))


def pgr_mix(material):
    return next(n for n in material.node_tree.nodes if n.type == 'MIX_SHADER')


regression.name = '头发'
base.image = alpha_fixture('PGR opaque', [1] * 16)
pgr_opaque = addon.toon_material(regression, 'PGR', settings)
assert pgr_opaque['mmd_lora_alpha_mode'] == 'OPAQUE'
assert not pgr_mix(pgr_opaque).inputs[0].is_linked
assert any(n.type == 'TEX_IMAGE' for n in pgr_opaque.node_tree.nodes)
base.image = alpha_fixture('PGR cutout', [1, 1, 0, 0] * 4)
pgr_cut = addon.toon_material(regression, 'PGR', settings)
assert pgr_cut['mmd_lora_alpha_mode'] == 'CUTOUT'
cut = next(n for n in pgr_cut.node_tree.nodes if n.type == 'MATH' and n.operation == 'GREATER_THAN')
assert abs(cut.inputs[1].default_value - settings.pgr_alpha_threshold) < .0001
assert pgr_cut.surface_render_method == 'DITHERED'
base.image = alpha_fixture('PGR sheer', [.5] * 16)
pgr_sheer = addon.toon_material(regression, 'PGR', settings)
assert pgr_sheer['mmd_lora_alpha_mode'] == 'SHEER'
assert pgr_sheer.surface_render_method == 'BLENDED'
assert pgr_mix(pgr_sheer).inputs[0].is_linked
# Sparse gradients without transparent holes still represent a sheer surface.
base.image = alpha_fixture('Endfield sparse sheer', [.5] + [1] * 15)
endfield_sheer = addon.toon_material(regression, 'ENDFIELD', settings)
assert endfield_sheer['mmd_lora_alpha_mode'] == 'SHEER'
assert endfield_sheer.surface_render_method == 'BLENDED'
# A mostly opaque texture with actual holes remains a clean cutout.
base.image = alpha_fixture('Endfield cutout', [1, 1, 0, 0] * 4)
endfield_cutout = addon.toon_material(regression, 'ENDFIELD', settings)
assert endfield_cutout['mmd_lora_alpha_mode'] == 'CUTOUT'
assert endfield_cutout.surface_render_method == 'DITHERED'
# Wuthering Waves ear fur carries a real alpha gradient and must blend smoothly.
regression.name = 'MI_Fur'
base.image = alpha_fixture('Wuthering fur gradient', [0, .25, .5, .75] * 4)
fur = addon.toon_material(regression, 'WUWA', settings)
assert material_role(regression) == 'FUR'
assert fur['mmd_lora_alpha_mode'] == 'SHEER'
assert fur.surface_render_method == 'BLENDED'
assert addon.alpha_policy(regression, 'FUR', 'WUWA', .5, base.image) == 'SHEER'
# Manual overrides win; other games keep the historical dithered path.
regression['mmd_lora_alpha'] = 'SOFT'
pgr_soft = addon.toon_material(regression, 'PGR', settings)
assert pgr_soft['mmd_lora_alpha_mode'] == 'SOFT' and pgr_soft.surface_render_method == 'DITHERED'
regression['mmd_lora_alpha'] = 'OPAQUE'
pgr_flat = addon.toon_material(regression, 'PGR', settings)
assert pgr_flat['mmd_lora_alpha_mode'] == 'OPAQUE'
assert not pgr_mix(pgr_flat).inputs[0].is_linked
pgr_ramp = next(n for n in pgr_flat.node_tree.nodes if n.type == 'VALTORGB')
assert all(abs(a - b) < .0001 for a, b in zip(pgr_ramp.color_ramp.elements[1].color, (0.90, 0.94, 1.0, 1.0)))
assert addon.STYLES['PGR'][1:] == (0.42, 0.35)
pgr_emission = next(n for n in pgr_flat.node_tree.nodes if n.type == 'EMISSION')
assert abs(pgr_emission.inputs['Strength'].default_value - .78) < .0001
nexus = addon.toon_material(regression, 'NEXUS', settings)
assert addon.STYLES['NEXUS'][0] == '崩坏：因缘精灵'
assert 'mmd_lora_lightmap_image' not in nexus
nexus_ramp = next(n for n in nexus.node_tree.nodes if n.type == 'VALTORGB')
assert all(abs(a - b) < .0001 for a, b in zip(nexus_ramp.color_ramp.elements[0].color, (0.28, 0.30, 0.46, 1.0)))
assert abs(next(n for n in nexus.node_tree.nodes if n.type == 'EMISSION').inputs['Strength'].default_value - 1) < .0001
del regression['mmd_lora_alpha']
regression.name = '头发'
hsr_hair = addon.toon_material(regression, 'HSR', settings)
assert hsr_hair['mmd_lora_alpha_mode'] == 'SOFT' and hsr_hair.surface_render_method == 'DITHERED'
base.image = source_image
# Authored overlays keep the soft path even under PGR.
regression.name = '目'
pgr_eye = addon.toon_material(regression, 'PGR', settings)
assert pgr_eye['mmd_lora_alpha_mode'] == 'SOFT'
# Feioni's back hair must retain strand colors with no studio/cast light.
# Exercise both hair slots, repeated-name imports, and an explicit role override.
from mathutils import Vector
for name in ('前发', '后发', '后发.001', 'Custom hair'):
    regression.name = name
    if name == 'Custom hair':
        regression['mmd_lora_role'] = 'HAIR'
    zzz_hair = addon.toon_material(regression, 'ZZZ', settings)
    assert zzz_hair['mmd_lora_role'] == 'HAIR'
    assert zzz_hair['mmd_lora_soft_light']
    assert not any(n.type == 'SHADERTORGB' for n in zzz_hair.node_tree.nodes)
    fill = next(n for n in zzz_hair.node_tree.nodes if n.type == 'VALTORGB')
    assert fill.color_ramp.interpolation == 'EASE'
    low, high = fill.color_ramp.elements
    assert .80 <= min(low.color[:3]) <= .83
    assert tuple(high.color) == (1, 1, 1, 1)
    direction = next(n for n in zzz_hair.node_tree.nodes if n.type == 'VECT_MATH')
    for normal in ((0, -1, 0), (1, 0, 0), (0, 1, 0)):
        light = fill.color_ramp.evaluate(Vector(normal).dot(direction.inputs[1].default_value))
        assert min(light[:3]) >= .80
    texture = next(n for n in zzz_hair.node_tree.nodes if n.type == 'TEX_IMAGE')
    assert texture.image == source_image
    assert shader.inputs['Alpha'].default_value == 1
    if 'mmd_lora_role' in regression:
        del regression['mmd_lora_role']
regression.name = '肌'
zzz_skin = addon.toon_material(regression, 'ZZZ', settings)
assert zzz_skin['mmd_lora_soft_light']
assert not any(n.type == 'SHADERTORGB' for n in zzz_skin.node_tree.nodes)
regression.name = 'Coat'
zzz_coat = addon.toon_material(regression, 'ZZZ', settings)
assert any(n.type == 'SHADERTORGB' for n in zzz_coat.node_tree.nodes)
fill = next(n for n in zzz_coat.node_tree.nodes if n.type == 'VALTORGB')
assert fill.color_ramp.interpolation == 'CONSTANT'
assert min(fill.color_ramp.elements[0].color[:3]) > .63
regression.name = '后发+'
zzz_highlight = addon.toon_material(regression, 'ZZZ', settings)
assert zzz_highlight['mmd_lora_role'] == 'HAIR_HIGHLIGHT'
assert zzz_highlight.surface_render_method == 'BLENDED'
assert not any(n.type == 'SHADERTORGB' for n in zzz_highlight.node_tree.nodes)
alpha = next(n for n in zzz_highlight.node_tree.nodes if n.type == 'MATH')
assert alpha.operation == 'MULTIPLY'
assert abs(alpha.inputs[1].default_value - settings.hair_highlight_strength) < .0001
assert alpha.inputs[0].links[0].from_socket.name == 'Alpha'
# The native half-transparent sock layer has an additive sphere highlight.
# Replace its graph without losing opacity, the base pattern or source data.
regression.name = '袜+'
shader.inputs['Alpha'].default_value = .5
zzz_stocking = addon.toon_material(regression, 'ZZZ', settings)
assert zzz_stocking['mmd_lora_role'] == 'STOCKING'
assert not zzz_stocking.get('mmd_lora_preserved_layer')
assert zzz_stocking.surface_render_method == 'BLENDED'
assert not any(n.type in {'SHADERTORGB', 'GROUP'} for n in zzz_stocking.node_tree.nodes)
alpha = next(n for n in zzz_stocking.node_tree.nodes if n.type == 'MATH')
assert alpha.inputs[1].default_value == .5
assert alpha.inputs[0].links[0].from_socket.name == 'Alpha'
assert next(n for n in zzz_stocking.node_tree.nodes if n.type == 'TEX_IMAGE').image == source_image
assert shader.inputs['Alpha'].default_value == .5
assert addon.toon_material(regression, 'HSR', settings).get('mmd_lora_preserved_layer')
shader.inputs['Alpha'].default_value = 1
regression.name = '眉睫'
assert material_role(regression) == 'EYE'
mingyin_lashes = addon.toon_material(regression, 'NEVERNESS', settings)
assert not any(n.type == 'SHADERTORGB' for n in mingyin_lashes.node_tree.nodes)
regression.name = '顔'
assert material_role(regression) == 'FACE'
lily_face = addon.toon_material(regression, 'WUWA', settings)
assert lily_face.get('mmd_lora_soft_light')
assert not any(n.type == 'SHADERTORGB' for n in lily_face.node_tree.nodes)
for name in ('前髪', '後髪'):
    regression.name = name
    assert material_role(regression) == 'HAIR'
regression.name = '瞳'
assert material_role(regression) == 'EYE'
lily_eye = addon.toon_material(regression, 'WUWA', settings)
assert not any(n.type == 'SHADERTORGB' for n in lily_eye.node_tree.nodes)
regression.name = '身体・脚'
assert material_role(regression) == 'MIXED_BODY'
lily_body = addon.toon_material(regression, 'WUWA', settings)
assert lily_body.get('mmd_lora_skin_fill')
assert any(n.type == 'SHADERTORGB' for n in lily_body.node_tree.nodes), 'Clothing must keep its cel branch'
assert any(n.type == 'SEPARATE_COLOR' and n.mode == 'HSV' for n in lily_body.node_tree.nodes)
assert next(n for n in lily_body.node_tree.nodes if n.type == 'TEX_IMAGE').image == source_image
assert not addon.toon_material(regression, 'HSR', settings).get('mmd_lora_skin_fill')
regression.name = '上着'
assert material_role(regression) == 'GENERIC'
assert not addon.toon_material(regression, 'WUWA', settings).get('mmd_lora_skin_fill')
regression.name = '目'
profiled_eye = addon.toon_material(regression, 'WUWA', settings)
assert profiled_eye['mmd_lora_role'] == 'EYE'
assert profiled_eye.surface_render_method == 'BLENDED'
assert not any(n.type == 'SHADERTORGB' for n in profiled_eye.node_tree.nodes)
zzz_eye = addon.toon_material(regression, 'ZZZ', settings)
assert zzz_eye.surface_render_method == 'DITHERED'
regression.name = '体肌+'
profiled_decal = addon.toon_material(regression, 'ZZZ', settings)
assert profiled_decal['mmd_lora_role'] == 'DECAL'
assert not any(n.type == 'SHADERTORGB' for n in profiled_decal.node_tree.nodes)
mesh_count = len(bpy.data.meshes)
for style in addon.STYLES:
    settings.style = style
    assert bpy.ops.ml.materials() == {'FINISHED'}
    assert body.active_material.name.endswith(style)
    assert any(n.type == 'BSDF_TRANSPARENT' for n in body.active_material.node_tree.nodes)

assert len(bpy.data.meshes) == mesh_count
addon.apply_apose(settings)
addon.neutralize_face(rig, addon.model_meshes(settings))
assert blink.value == 0 and abs(structural.value-.3) < .0001
addon.unregister()
print('MMD_LORA_MATERIALS_OK: seven styles, texture repair, private alpha copies, PGR alpha classification; no images rendered')
