import os
import tempfile

import bpy


# This is needed since 5.3 as the viewer node image wont update unless its open somewhere
def ensure_viewer_in_image_editor():
    viewer = bpy.data.images.get("Viewer Node")
    # bpy.ops.wm.window_new()
    area = min(bpy.context.window_manager.windows[-1].screen.areas, key=lambda a: a.width * a.height)
    area.type = "IMAGE_EDITOR"
    for space in area.spaces:
        if space.type == "IMAGE_EDITOR":
            space.image = viewer
    return bpy.context.window_manager.windows[-1]


def capture_bake_scene_state(scene):
    return {
        "render_engine": scene.render.engine,
        "cycles_samples": scene.cycles.samples,
        "resolution_x": scene.render.resolution_x,
        "resolution_y": scene.render.resolution_y,
        "resolution_percentage": scene.render.resolution_percentage,
        "bake_use_clear": scene.render.bake.use_clear,
        "bake_use_selected_to_active": scene.render.bake.use_selected_to_active,
        "bake_margin": scene.render.bake.margin,
        "compositor_device": scene.render.compositor_device,
        "compositing_node_group": scene.compositing_node_group,
    }


def restore_bake_scene_state(scene, state):
    scene.render.engine = state["render_engine"]
    scene.cycles.samples = state["cycles_samples"]
    scene.render.resolution_x = state["resolution_x"]
    scene.render.resolution_y = state["resolution_y"]
    scene.render.resolution_percentage = state["resolution_percentage"]
    scene.render.bake.use_clear = state["bake_use_clear"]
    scene.render.bake.use_selected_to_active = state["bake_use_selected_to_active"]
    scene.render.bake.margin = state["bake_margin"]
    scene.render.compositor_device = state["compositor_device"]
    scene.compositing_node_group = state["compositing_node_group"]


def get_baked_material_modifier(obj):
    return next(
        (
            modifier for modifier in obj.modifiers
            if modifier.type == "NODES"
            and (
                modifier.name == "EZBake"
                or (modifier.node_group is not None and modifier.node_group.name == "EZBake")
            )
        ),
        None,
    )


def disable_baked_material_modifier(obj):
    modifier = get_baked_material_modifier(obj)
    if modifier is None:
        return

    modifier.show_viewport = False
    modifier.show_render = False


def remap_image_datablock(image, replacement):
    image_name = image.name
    colorspace = image.colorspace_settings.name
    alpha_mode = image.alpha_mode
    use_fake_user = image.use_fake_user
    replacement.colorspace_settings.name = colorspace
    replacement.alpha_mode = alpha_mode
    replacement.use_fake_user = use_fake_user
    image.user_remap(replacement)
    bpy.data.images.remove(image, do_unlink=True)
    replacement.name = image_name
    return replacement


def persist_baked_image(image, obj, map, obj_props, scene):
    if obj_props.save_path == "":
        if image.source == "GENERATED":
            image_name = image.name
            with tempfile.TemporaryDirectory(prefix="ezbake-pack-") as temp_dir:
                temp_path = os.path.join(temp_dir, f"{image_name}.exr")
                image.file_format = "OPEN_EXR"
                image.save(filepath=temp_path)
                packed_image = bpy.data.images.load(temp_path, check_existing=False)
                packed_image.pack()
                if packed_image.packed_file is None:
                    bpy.data.images.remove(packed_image, do_unlink=True)
                    raise RuntimeError(f"Could not pack baked image: {image_name}")
                packed_image.filepath_raw = ""
                image = remap_image_datablock(image, packed_image)
        else:
            image.pack()
            image.filepath_raw = ""
        return image

    format_dict = {
        "JPG": ("jpg", "JPEG"),
        "PNG": ("png", "PNG"),
    }
    file_ext, blender_format = format_dict[obj_props.file_format]
    save_dir = bpy.path.abspath(obj_props.save_path)
    os.makedirs(save_dir, exist_ok=True)
    filepath = os.path.join(save_dir, f"{obj.name}_{map}.{file_ext}")

    image.file_format = blender_format
    image.filepath_raw = filepath
    if obj_props.file_format == "JPG":
        image.save(filepath=filepath, quality=obj_props.file_format_quality)
    else:
        image_settings = scene.render.image_settings
        original_format = image_settings.file_format
        original_compression = image_settings.compression
        try:
            image_settings.file_format = "PNG"
            image_settings.compression = obj_props.file_format_compression
            image.save_render(filepath, scene=scene)
        finally:
            image_settings.file_format = original_format
            image_settings.compression = original_compression

    if not os.path.isfile(filepath):
        raise RuntimeError(f"Baked image was not written: {filepath}")

    external_image = bpy.data.images.load(filepath, check_existing=False)
    external_image = remap_image_datablock(image, external_image)

    if obj_props.save_path.startswith("//"):
        external_image.filepath_raw = bpy.path.relpath(filepath)

    return external_image