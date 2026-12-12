import bpy
import math
import mathutils
import os
import shutil
import tempfile


BILLBOARD_NODE_GROUP_NAME = "EZBake_billboard"
BILLBOARD_MAPS = [
    ["color", None, None],
    ["roughness", "Roughness", "roughness"],
    ["metallic", "Metallic", "metallic"],
    ["normal", None, None],
    ["alpha", None, None],
    ["emission", "Emission Color", "emission"],
]


def get_billboard_rotation(obj_props):
    match obj_props.billboard_angle_preset:
        case "TOP":
            return mathutils.Euler((0, 0, 0))
        case "BOTTOM":
            return mathutils.Euler((math.radians(180), 0, 0))
        case "FRONT":
            return mathutils.Euler((math.radians(90), 0, 0))
        case "BACK":
            return mathutils.Euler((math.radians(90), 0, math.radians(180)))
        case "LEFT":
            return mathutils.Euler((math.radians(90), 0, math.radians(90)))
        case "RIGHT":
            return mathutils.Euler((math.radians(90), 0, math.radians(-90)))
        case "CUSTOM":
            return mathutils.Euler(obj_props.billboard_angle)


def ensure_aov_exists(map_name):
    aovs = bpy.context.view_layer.aovs
    map_info = next(info for info in BILLBOARD_MAPS if info[0] == map_name)
    aov_name = f"EZBake_billboard_{map_info[2].lower()}"
    if aovs.get(aov_name) is None:
        aov = aovs.add()
        aov.name = aov_name


def connect_shader_input_to_aov(material, map_name):
    from . import get_shader_node

    map_info = next(info for info in BILLBOARD_MAPS if info[0] == map_name)
    input_name = map_info[1]
    if input_name is None or map_info[2] is None:
        return

    nodes = material.node_tree.nodes
    links = material.node_tree.links
    shader = get_shader_node(material)

    if shader is None:
        raise Exception(f"No shader Found in material {material.name}")
    link = next((l for l in links if l.to_node == shader and l.to_socket.name == input_name), None)

    aov_name = f"EZBake_billboard_{map_info[2].lower()}"
    aov_node = nodes.get(aov_name)
    if aov_node is None:
        aov_node = nodes.new("ShaderNodeOutputAOV")
        aov_node.aov_name = aov_name
        aov_node.name = aov_name

    if shader.inputs.get(input_name) is not None:
        if link is None:
            value = shader.inputs[input_name].default_value
            if type(value) is float:
                value = (value, value, value, 1.0)
            aov_node.inputs[0].default_value = value
        else:
            links.new(link.from_socket, aov_node.inputs[0])
            aov_node.location = link.from_node.location_absolute + mathutils.Vector((300, 0))


class OBJECT_OT_ez_bake_billboard_pre(bpy.types.Operator):
    bl_idname = "object.ez_bake_billboard_pre"
    bl_label = "Bake Billboard"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        from . import get_or_import, utils

        obj = context.object
        obj_props = obj.ez_bake_object_props
        utils.disable_baked_material_modifier(obj)

        scene = bpy.data.scenes.new("EZBake_billboard")
        scene.cycles.use_denoising = False
        scene.ez_bake_steps = context.scene.ez_bake_steps
        scene.ez_bake_current_step = context.scene.ez_bake_current_step
        scene.collection.objects.link(obj)
        for window in context.window_manager.windows:
            window.scene = scene
        context.window.scene = scene

        bpy.ops.object.camera_add()
        cam = context.object
        cam.data.type = "ORTHO"

        billboard_rotation = get_billboard_rotation(obj_props)
        scene["ez_bake_billboard_object_name"] = obj.name
        obj.rotation_euler = (
            billboard_rotation.to_quaternion().inverted() @ obj.rotation_euler.to_quaternion()
        ).to_euler(obj.rotation_mode)
        cam.rotation_euler = (0, 0, 0)

        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'VIEW_3D':
                    region = next(r for r in area.regions if r.type == 'WINDOW')
                    with context.temp_override(window=window, area=area, region=region):
                        bpy.ops.view3d.view_camera()
                    break

        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        context.view_layer.objects.active = obj

        billboard_node_group = get_or_import("node_groups", BILLBOARD_NODE_GROUP_NAME)
        context.scene.compositing_node_group = billboard_node_group

        context.scene.render.resolution_x = int(obj_props.resolution)
        context.scene.render.resolution_y = int(obj_props.resolution)
        context.scene.render.film_transparent = True
        context.scene.view_settings.view_transform = "Standard"
        scene.camera = cam
        bpy.ops.view3d.camera_to_view_selected()

        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'VIEW_3D':
                    region = next(r for r in area.regions if r.type == 'WINDOW')
                    with context.temp_override(window=window, area=area, region=region):
                        bpy.ops.view3d.view_center_camera()
                        bpy.ops.view3d.zoom(delta=-4)
                    break

        cam.data.ortho_scale *= (1.0 + (obj_props.billboard_margin / 100.0))

        billboard_node_group.nodes["File Output"].file_name = obj.name + "_billboard_"
        if obj_props.save_path:
            output_directory = bpy.path.abspath(obj_props.save_path)
            os.makedirs(output_directory, exist_ok=True)
            scene["ez_bake_billboard_temp_dir"] = ""
        else:
            output_directory = tempfile.mkdtemp(prefix="ezbake_billboard_")
            scene["ez_bake_billboard_temp_dir"] = output_directory
        billboard_node_group.nodes["File Output"].directory = output_directory
        billboard_node_group.nodes["Render Layers"].scene = context.scene

        output_node = billboard_node_group.nodes["File Output"]
        output_node.format.file_format = "JPEG" if obj_props.file_format == "JPG" else "PNG"

        for map_name, shader_input, aov_name in BILLBOARD_MAPS:
            output_link = next(
                (link for link in billboard_node_group.links
                 if link.to_node == output_node and link.to_socket.name == map_name),
                None,
            )
            if output_link is not None:
                output_link.from_node.inputs[0].default_value = getattr(obj_props, f"bake_{map_name}")

        for map_name, shader_input, aov_name in BILLBOARD_MAPS:
            if aov_name is not None and getattr(obj_props, f"bake_{map_name}"):
                ensure_aov_exists(map_name)

        for material_slot in obj.material_slots:
            material = material_slot.material
            if material is not None:
                for map_name, shader_input, aov_name in BILLBOARD_MAPS:
                    if aov_name is not None and getattr(obj_props, f"bake_{map_name}"):
                        connect_shader_input_to_aov(material, map_name)

        view_layer = bpy.context.view_layer
        if obj_props.bake_color:
            view_layer.use_pass_diffuse_color = True
        view_layer.use_pass_ambient_occlusion = True
        if obj_props.bake_normal:
            view_layer.use_pass_normal = True
        context.scene.render.engine = "CYCLES"
        context.scene.cycles.device = "GPU"
        context.scene.cycles.samples = obj_props.samples
        context.scene.cycles.use_adaptive_sampling = False
        return {"FINISHED"}


class OBJECT_OT_ez_bake_billboard_post(bpy.types.Operator):
    bl_idname = "object.ez_bake_billboard_post"
    bl_label = "Bake Billboard"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        from . import setup_update_baked_material, utils

        scene = context.scene
        object_name = scene.get("ez_bake_billboard_object_name")
        temp_dir = scene.get("ez_bake_billboard_temp_dir", "")
        obj = bpy.data.objects.get(object_name) if object_name else context.object
        obj_props = obj.ez_bake_object_props if obj is not None else None

        if obj is not None and obj_props is not None:
            output_directory = bpy.path.abspath(obj_props.save_path) if obj_props.save_path else temp_dir
            file_ext = "jpg" if obj_props.file_format == "JPG" else "png"

            for map_name in ("color", "roughness", "metallic", "normal", "alpha", "emission", "ao"):
                if not getattr(obj_props, f"bake_{map_name}", False):
                    continue
                if map_name == "ao":
                    continue

                image_name = f"{obj.name}_billboard_{map_name}"
                filepath = os.path.join(output_directory, f"{image_name}.{file_ext}")
                if not os.path.isfile(filepath):
                    continue

                existing = bpy.data.images.get(image_name)
                external_image = bpy.data.images.load(filepath, check_existing=False)
                external_image.name = image_name

                if obj_props.save_path:
                    if obj_props.save_path.startswith("//"):
                        external_image.filepath_raw = bpy.path.relpath(filepath)
                else:
                    external_image.pack()
                    external_image.filepath_raw = ""

                if existing is not None and existing != external_image:
                    utils.remap_image_datablock(existing, external_image)

            if obj_props.setup_update_baked_material:
                setup_update_baked_material(obj, billboard=True)

        modifier = utils.get_baked_material_modifier(obj)
        if modifier is not None:
            obj.modifiers.remove(modifier)

        if obj is not None and object_name is not None:
            billboard_rotation = get_billboard_rotation(obj.ez_bake_object_props)
            obj.rotation_euler = (
                billboard_rotation.to_quaternion() @ obj.rotation_euler.to_quaternion()
            ).to_euler(obj.rotation_mode)
            del scene["ez_bake_billboard_object_name"]

        cleanup_billboard_aovs(obj)

        base_scene = bpy.data.scenes.get("Scene")
        if base_scene is not None:
            base_scene.ez_bake_current_step = -1
            base_scene.ez_bake_steps = ""
        bpy.data.scenes.remove(context.scene)
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)
        for window in context.window_manager.windows:
            window.scene = bpy.data.scenes["Scene"]

        return {"FINISHED"}


def cleanup_billboard_aovs(obj):
    if obj is not None:
        for material_slot in obj.material_slots:
            material = material_slot.material
            if material is None or material.node_tree is None:
                continue
            nodes = material.node_tree.nodes
            for node in list(nodes):
                if node.bl_idname == "ShaderNodeOutputAOV" and (
                    node.name.startswith("EZBake_billboard_")
                    or getattr(node, "aov_name", "").startswith("EZBake_billboard_")
                ):
                    nodes.remove(node)

    aovs = bpy.context.view_layer.aovs
    for aov in list(aovs):
        if aov.name.startswith("EZBake_billboard_"):
            try:
                aovs.remove(aov)
            except (TypeError, ValueError, AttributeError):
                index = next((i for i, item in enumerate(aovs) if item == aov), None)
                if index is not None:
                    aovs.remove(index)


class OBJECT_OT_ez_bake_setup_billboard_object(bpy.types.Operator):
    bl_idname = "object.ez_bake_setup_billboard_object"
    bl_label = "Setup Billboard Object"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = context.object
        if obj is None or obj.type != "MESH":
            self.report({"WARNING"}, "Select a mesh object")
            return {"CANCELLED"}

        obj_props = obj.ez_bake_object_props
        material_name = f"{obj.name}_billboard"
        material = bpy.data.materials.get(material_name)
        if material is None:
            material = bpy.data.materials.new(name=material_name)
            material.use_nodes = True

        billboard_rotation = get_billboard_rotation(obj_props)
        inverse_view = billboard_rotation.to_quaternion().inverted()
        projected_width = 0.0
        projected_height = 0.0

        object_origin = obj.matrix_world.translation
        for corner in obj.bound_box:
            world_corner = obj.matrix_world @ mathutils.Vector(corner)
            projected_point = inverse_view @ (world_corner - object_origin)
            projected_width = max(projected_width, abs(projected_point.x) * 2.0)
            projected_height = max(projected_height, abs(projected_point.y) * 2.0)

        plane_size = max(projected_width, projected_height)
        if plane_size <= 0.0:
            fallback_size = max(obj.dimensions)
            plane_size = fallback_size if fallback_size > 0.0 else 1.0
        plane_size *= 1.0 + (obj_props.billboard_margin / 100.0)

        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=obj.matrix_world.translation, rotation=(0.0, 0.0, 0.0))
        plane = context.object
        plane.name = material_name
        plane.data.materials.clear()
        plane.data.materials.append(material)

        plane.dimensions = (plane_size, plane_size, 0.0)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        plane.rotation_euler = billboard_rotation

        object_spacing = obj.dimensions.length
        if object_spacing <= 0.0:
            object_spacing = max(obj.dimensions)
        plane.location = obj.matrix_world.translation + mathutils.Vector((1.5 * object_spacing, 0.0, 0.0))

        bpy.ops.object.select_all(action="DESELECT")
        plane.select_set(True)
        context.view_layer.objects.active = plane
        return {"FINISHED"}


CLASSES = (
    OBJECT_OT_ez_bake_billboard_pre,
    OBJECT_OT_ez_bake_billboard_post,
    OBJECT_OT_ez_bake_setup_billboard_object,
)


def register():
    for operator_class in CLASSES:
        bpy.utils.register_class(operator_class)


def unregister():
    for operator_class in reversed(CLASSES):
        bpy.utils.unregister_class(operator_class)