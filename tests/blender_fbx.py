"""blender -b --factory-startup --python tests/blender_fbx.py -- <out dir>
Writes cube_static.fbx (mesh only) and cube_skinned.fbx (mesh + one-bone armature) with FBX export settings
reported to import into the RS2 SDK."""
import bpy, os, sys
out = sys.argv[sys.argv.index('--') + 1]
os.makedirs(out, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'; scene.unit_settings.scale_length = 0.01
bpy.ops.mesh.primitive_cube_add(size=100, location=(0, 0, 50))
cube = bpy.context.active_object; cube.name = 'Cube'
bpy.ops.object.shade_flat()
common = dict(apply_unit_scale=True, apply_scale_options='FBX_SCALE_UNITS', global_scale=1.0, axis_forward='Y', axis_up='Z',
              bake_space_transform=False, use_mesh_modifiers=False, mesh_smooth_type='FACE', use_tspace=False,
              add_leaf_bones=False, primary_bone_axis='Y', secondary_bone_axis='X', armature_nodetype='NULL',
              bake_anim=False, path_mode='STRIP')
bpy.ops.object.select_all(action='DESELECT'); cube.select_set(True)
bpy.ops.export_scene.fbx(filepath=os.path.join(out, 'cube_static.fbx'), use_selection=True, object_types={'MESH'}, **common)
bpy.ops.object.armature_add(location=(0, 0, 0))
arm = bpy.context.active_object; arm.name = 'Armature'
bpy.ops.object.mode_set(mode='EDIT'); b = arm.data.edit_bones[0]; b.name = 'Root'; b.head = (0, 0, 0); b.tail = (0, 0, 50)
bpy.ops.object.mode_set(mode='OBJECT')
vg = cube.vertex_groups.new(name='Root'); vg.add(list(range(len(cube.data.vertices))), 1.0, 'REPLACE')
cube.parent = arm; m = cube.modifiers.new('Armature', 'ARMATURE'); m.object = arm
bpy.ops.object.select_all(action='DESELECT'); arm.select_set(True); cube.select_set(True)
bpy.ops.export_scene.fbx(filepath=os.path.join(out, 'cube_skinned.fbx'), use_selection=True, object_types={'ARMATURE', 'MESH'}, **common)
print('FBXTEST wrote', os.listdir(out))
